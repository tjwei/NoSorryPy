"""IR of ordinary Python functions (dyn.py) -> LLVM IR -> an object file in the cache -> memory."""
import os


from . import be_llvm
from .ir import INT, NONE, OBJ
from .llvm import ll
from .runtime import RT, SYMBOLS

OFF_IP, OFF_LOCALS, OFF_BREAKER = 56, 80, 24          # checked in rt_py.c
CTY = {"ts": "ptr", "frame": "ptr", "cache": "ptr", "cell": "ptr", "slot": "ptr", OBJ: "ptr", INT: "i64", "out": "ptr"}

HEAD = """
define internal void @decref(ptr %p, ptr %fr, i64 %at) #0 {
  %r = load i32, ptr %p
  %i = icmp slt i32 %r, 0
  br i1 %i, label %done, label %live
live:
  %n = add i32 %r, -1
  store i32 %n, ptr %p
  %z = icmp eq i32 %n, 0
  br i1 %z, label %free, label %done, !prof !1
free:
  %f = load ptr, ptr GONE, !invariant.load !3
  tail call void %f(ptr %p, ptr %fr, i64 %at)
  br label %done
done:
  ret void
}
define internal void @incref(ptr %p) #2 {
  %r = load i32, ptr %p
  %i = icmp ult i32 %r, -1073741824
  %d = zext i1 %i to i32
  %n = add i32 %r, %d
  store i32 %n, ptr %p
  ret void
}
define internal ptr @takelocal(ptr %s) #2 {
  %v = load ptr, ptr %s
  store ptr inttoptr (i64 1 to ptr), ptr %s
  %x = ptrtoint ptr %v to i64
  %p = call ptr @llvm.ptrmask.p0.i64(ptr %v, i64 -2)
  %b = icmp ugt i64 %x, 1
  %l = trunc i64 %x to i1
  %c = and i1 %b, %l
  br i1 %c, label %lent, label %done
lent:
  call void @incref(ptr %p)
  br label %done
done:
  ret ptr %p
}
define internal void @setlocal(ptr %s, ptr %v, ptr %fr, i64 %at) #2 {
  %old = load ptr, ptr %s
  store ptr %v, ptr %s
  %x = ptrtoint ptr %old to i64
  %b = trunc i64 %x to i1
  br i1 %b, label %done, label %some
some:
  call void @decref(ptr %old, ptr %fr, i64 %at)
  br label %done
done:
  ret void
}
"""


def address(name):
    """Where the module's own table holds a runtime function: the object file has no outside symbols."""
    return f"getelementptr (ptr, ptr @F, i64 {SYMBOLS.index(name)})"


class Emit(be_llvm.Emit):
    def __init__(self, best, quick):
        super().__init__({}, {})
        self.best, self.quick, self.k = best, quick, -1        # best: every function is one of the often used

    def func(self, f):
        self.f, self.out, self.n = f, [], 0
        self.k += 1
        self.count = not self.best and self.k not in self.quick
        w = self.w
        w(f"define hidden ptr @{f.name}(ptr %func, ptr %args, i64 %nf, ptr %kw) #{3 if self.count and self.quick else 0} {{\nstart:")
        for x in f.locals:
            w(f"  %v_{x} = alloca ptr")
        w(f"  %argv = alloca [{f.argv + 1} x ptr]")
        w(f"  %push = load ptr, ptr {address('push')}, !invariant.load !3\n" + "  %r = call {ptr, ptr} %push(ptr %func, ptr %args, i64 %nf, ptr %kw)\n  %ts = extractvalue {ptr, ptr} %r, 0\n  %fr = extractvalue {ptr, ptr} %r, 1")
        w("  %bad = icmp eq ptr %fr, null\n  br i1 %bad, label %none, label %go, !prof !1\nnone:\n  ret ptr %ts\ngo:")
        w(f"  %ipp = getelementptr i8, ptr %fr, i64 {OFF_IP}\n  %ip0 = load ptr, ptr %ipp\n  br label %{f.blocks[0].name}")
        order = [b for b in f.blocks if not b.cold] + [b for b in f.blocks if b.cold]
        for b in order:
            w(f"{b.name}:")
            for i in [*b.ins, b.term]:
                getattr(self, "o_" + i.op)(i)
        w("}")
        return "\n".join(self.out)

    def v(self, a):
        return super().v(a)

    def fn(self, name):
        return self.new(f"load ptr, ptr {address(name)}, !invariant.load !3")

    def local(self, a):
        return self.new(f"getelementptr i8, ptr %fr, i64 {OFF_LOCALS + 8 * a.v}")

    def o_const(self, i):
        self.set(i, f"load ptr, ptr {self.new(f'getelementptr ptr, ptr @K, i64 {i.args[0].v}')}, !invariant.load !3")

    def o_setip(self, i):
        self.w(f"  store ptr {self.new(f'getelementptr i8, ptr %ip0, i64 {i.args[0].v}')}, ptr %ipp")

    def o_getlocal(self, i):
        self.set(i, f"call ptr @llvm.ptrmask.p0.i64(ptr {self.new(f'load ptr, ptr {self.local(i.args[0])}')}, i64 -2)")

    def o_takelocal(self, i):
        self.set(i, f"call ptr @takelocal(ptr {self.local(i.args[0])})")

    def o_setlocal(self, i):
        v = self.v(i.args[1])
        if v == "null":
            v = "inttoptr (i64 1 to ptr)"
        elif i.mode == "null":
            v = self.new(f"select i1 {self.new(f'icmp eq ptr {v}, null')}, ptr inttoptr (i64 1 to ptr), ptr {v}")
        self.w(f"  call void @setlocal(ptr {self.local(i.args[0])}, ptr {v}, {self.here(i)})")

    def here(self, i):
        """Where the function is: noted when an object goes away, for what its destructor tells (a warning, a traceback)"""
        return f"ptr %fr, i64 {i.line}"

    def o_incref(self, i):
        self.w(f"  call void @incref(ptr {self.v(i.args[0])})")

    def o_decref(self, i):
        self.w(f"  call void @decref(ptr {self.v(i.args[0])}, {self.here(i)})")

    def o_incref0(self, i):
        self.w(f"  call void {self.fn("incref0")}(ptr {self.v(i.args[0])})")

    def o_same(self, i):
        self.set(i, f"icmp eq ptr {self.v(i.args[0])}, {self.v(i.args[1])}")

    def o_isnull(self, i):
        self.set(i, f"icmp eq ptr {self.v(i.args[0])}, null")

    def o_nonzero(self, i):
        self.set(i, f"icmp ne i64 {self.v(i.args[0])}, 0")

    def o_out(self, i):
        self.set(i, f"load ptr, ptr {self.new(f'getelementptr ptr, ptr %argv, i64 {i.args[0].v}')}")

    def o_poll(self, i):
        if self.count:                          # here a function begins, and each round of a loop: module.py asks which are worth more work
            at = self.new(f"getelementptr i64, ptr @H, i64 {self.k}")
            self.w(f"  store i64 {self.new(f'add i64 {self.new(f'load i64, ptr {at}')}, 1')}, ptr {at}")
        x = self.new(f"load atomic i64, ptr {self.new(f'getelementptr i8, ptr %ts, i64 {OFF_BREAKER}')} monotonic, align 8")
        quiet = self.new(f"icmp eq i64 {self.new(f'and i64 {x}, 255')}, 0")
        self.n += 1
        k = self.n
        self.w(f"  br i1 {quiet}, label %k{k}, label %p{k}, !prof !2\np{k}:")
        ok = self.new(f"icmp eq i64 {self.new(f'call i64 {self.fn('pending')}(ptr %ts)')}, 0")
        self.w(f"  br i1 {ok}, label %k{k}, label %{i.err.name}, !prof !2\nk{k}:")

    def o_global(self, i):
        cell = self.new(f"getelementptr ptr, ptr @G, i64 {i.args[0].v}")
        a = self.new(f"load ptr, ptr {cell}")
        self.n += 1
        k = self.n
        self.w(f"  br i1 {self.new(f'icmp eq ptr {a}, null')}, label %m{k}, label %h{k}, !prof !1\nh{k}:\n  call void @incref(ptr {a})\n  br label %k{k}\nm{k}:")
        r = self.new(f"call {{i64, ptr}} {self.fn("global")}(ptr {cell}, ptr %fr, ptr {self.v(i.args[1])})")
        b = self.new(f"extractvalue {{i64, ptr}} {r}, 1")
        self.w(f"  br i1 {self.new(f'icmp eq ptr {b}, null')}, label %{i.err.name}, label %k{k}, !prof !1\nk{k}:")
        self.set(i, f"phi ptr [{a}, %h{k}], [{b}, %m{k}]")

    def o_rt(self, i):
        ts, t, raises = RT[i.mode]
        args, given = [], iter(i.args)
        for a in ts:
            if a == "ts":
                args.append("ptr %ts")
            elif a == "frame":
                args.append("ptr %fr")
            elif a == "out":
                args.append("ptr %argv")
            elif a == "args":
                vs = next(given)
                for k, x in enumerate(vs):
                    self.w(f"  store ptr {self.v(x)}, ptr {self.new(f'getelementptr ptr, ptr %argv, i64 {k}')}")
                args.append(f"ptr %argv, i64 {len(vs)}")
            elif a == "cache":
                args.append(f"ptr {self.new(f'getelementptr [4 x i64], ptr @C, i64 {next(given).v}')}")
            elif a == "slot":
                args.append(f"ptr {self.local(next(given))}")
            else:
                args.append(f"{CTY[a]} {self.v(next(given))}")
        self.finish_call(i, f"{be_llvm.res(t, raises)} {self.fn(i.mode)}({', '.join(args)})", t, raises)

    def fail(self, cond, i, raise_=None):
        self.n += 1
        self.w(f"  br i1 {cond}, label %{i.err.name}, label %k{self.n}, !prof !1\nk{self.n}:")

    def o_ret(self, i):
        self.w(f"  ret ptr {self.v(i.args[0])}")

    def o_reterr(self, i):
        self.w("  ret ptr null")


def text(funcs, t, best=True, often=()):
    e = Emit(best, often)
    code = [e.func(f) for f in funcs]
    out = [f"@F = hidden global [{len(SYMBOLS)} x ptr] zeroinitializer", f"@K = hidden global [{len(t.consts) + 1} x ptr] zeroinitializer", f"@G = hidden global [{len(t.cells) + 1} x ptr] zeroinitializer", f"@C = internal global [{t.caches + 1} x [4 x i64]] zeroinitializer", f"@H = hidden global [{len(funcs) + 1} x i64] zeroinitializer"]
    out += ["declare ptr @llvm.ptrmask.p0.i64(ptr, i64)", HEAD.replace("GONE", address("gone")), *code, "attributes #0 = { nounwind }\nattributes #2 = { alwaysinline nounwind }\nattributes #3 = { nounwind noinline optnone }",
            '!1 = !{!"branch_weights", i32 1, i32 1048575}\n!2 = !{!"branch_weights", i32 1048575, i32 1}\n!3 = !{}']
    return "\n".join(out)


def compile_(funcs, t, opt=1, often=()):
    """opt 0: quickly, except the functions with the numbers `often`; 1: registers and instructions chosen with care, six times the work.  All passes of -O1 before that would double it
    once more, for nothing measurable: the time goes to references and calls, which they cannot remove.  (NewGVN would find a little, but does not always end.)"""
    be_llvm.machine(0, None)                          # initialises LLVM
    m, tm = ll.parse_assembly(text(funcs, t, opt > 0, often)), be_llvm.machine(1 if opt or often else 0, None)
    m.triple, m.data_layout = tm.triple, str(tm.target_data)
    pm = ll.create_new_module_pass_manager()
    pm.add_always_inliner_pass()
    pm.add_simplify_cfg_pass()
    pm.run(m, ll.create_pass_builder(tm, ll.create_pipeline_tuning_options(speed_level=1)))
    return tm.emit_object(m)
