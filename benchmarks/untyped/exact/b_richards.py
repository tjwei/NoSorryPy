"""Richards: OS task scheduler. Polymorphic calls, linked structures, small ints."""
from __future__ import annotations
from fastpy import native
__fastpy_exact__ = True
IDLE = 1
WORKER = 2
HANDLERA = 3
HANDLERB = 4
DEVA = 5
DEVB = 6
KDEV = 1000
KWORK = 1001

@native
class Packet:
    link: Packet | None
    ident: int
    kind: int
    datum: int
    data: list[int]

    def __init__(self, link: Packet | None, ident: int, kind: int) -> None:
        self.link = link
        self.ident = ident
        self.kind = kind
        self.datum = 0
        self.data = [0] * 4

@native
def append_to(pkt: Packet | None, lst: Packet | None) -> Packet | None:
    pkt.link = None
    if lst is None:
        return pkt
    p: Packet | None = lst
    while p.link is not None:
        p = p.link
    p.link = pkt
    return lst

@native
class Task:
    link: Task | None
    ident: int
    pri: int
    inp: Packet | None
    pending: bool
    waiting: bool
    holding: bool
    s: Sched

    def __init__(self, ident: int, pri: int, inp: Packet | None, waiting: bool, s: Sched) -> None:
        self.link = s.tasks
        self.ident = ident
        self.pri = pri
        self.inp = inp
        self.pending = inp is not None
        self.waiting = waiting
        self.holding = False
        self.s = s
        s.tasks = self
        s.table[ident] = self

    def fn(self, pkt: Packet | None) -> None:
        return None

    def add_packet(self, p: Packet | None, old: Task) -> Task:
        if self.inp is None:
            self.inp = p
            self.pending = True
            if self.pri > old.pri:
                return self
        else:
            append_to(p, self.inp)
        return old

    def run_task(self) -> Task | None:
        msg: Packet | None = None
        if self.pending and self.waiting and (not self.holding):
            msg = self.inp
            self.inp = msg.link
            self.waiting = False
            self.pending = self.inp is not None
        return self.fn(msg)

    def wait_task(self) -> Task:
        self.waiting = True
        return self

    def hold(self) -> Task | None:
        self.s.holds += 1
        self.holding = True
        return self.link

    def release(self, i: int) -> Task | None:
        t: Task | None = self.s.table[i]
        t.holding = False
        if t.pri > self.pri:
            return t
        return self

    def qpkt(self, pkt: Packet | None) -> Task:
        t: Task | None = self.s.table[pkt.ident]
        self.s.qpkts += 1
        pkt.link = None
        pkt.ident = self.ident
        return t.add_packet(pkt, self)

@native
class Sched:
    tasks: Task | None
    table: list[Task | None]
    holds: int
    qpkts: int

    def __init__(self) -> None:
        self.tasks = None
        self.table = [None] * 10
        self.holds = 0
        self.qpkts = 0

@native
class Device(Task):
    pend: Packet | None

    def __init__(self, i: int, p: int, w: None, waiting: bool, s: Sched) -> None:
        Task.__init__(self, i, p, w, waiting, s)
        self.pend = None

    def fn(self, pkt: Packet | None) -> Task | None:
        if pkt is None:
            pkt = self.pend
            if pkt is None:
                return self.wait_task()
            self.pend = None
            return self.qpkt(pkt)
        self.pend = pkt
        return self.hold()

@native
class Handler(Task):
    work: Packet | None
    dev: Packet | None

    def __init__(self, i: int, p: int, w: Packet, waiting: bool, s: Sched) -> None:
        Task.__init__(self, i, p, w, waiting, s)
        self.work = None
        self.dev = None

    def fn(self, pkt: Packet | None) -> Task:
        if pkt is not None:
            if pkt.kind == KWORK:
                self.work = append_to(pkt, self.work)
            else:
                self.dev = append_to(pkt, self.dev)
        work: Packet | None = self.work
        if work is None:
            return self.wait_task()
        count = work.datum
        if count >= 4:
            self.work = work.link
            return self.qpkt(work)
        dev: Packet | None = self.dev
        if dev is None:
            return self.wait_task()
        self.dev = dev.link
        dev.datum = work.data[count]
        work.datum = count + 1
        return self.qpkt(dev)

@native
class Idle(Task):
    control: int
    count: int

    def __init__(self, i: int, p: int, w: None, waiting: bool, s: Sched) -> None:
        Task.__init__(self, i, p, w, waiting, s)
        self.control = 1
        self.count = 10000

    def fn(self, pkt: Packet | None) -> Task | None:
        self.count -= 1
        if self.count == 0:
            return self.hold()
        if self.control & 1 == 0:
            self.control //= 2
            return self.release(DEVA)
        self.control = self.control // 2 ^ 53256
        return self.release(DEVB)

@native
class Worker(Task):
    dest: int
    count: int

    def __init__(self, i: int, p: int, w: Packet, waiting: bool, s: Sched) -> None:
        Task.__init__(self, i, p, w, waiting, s)
        self.dest = HANDLERA
        self.count = 0

    def fn(self, pkt: Packet | None) -> Task:
        if pkt is None:
            return self.wait_task()
        dest = HANDLERB if self.dest == HANDLERA else HANDLERA
        self.dest = dest
        pkt.ident = dest
        pkt.datum = 0
        for i in range(4):
            self.count += 1
            if self.count > 26:
                self.count = 1
            pkt.data[i] = 64 + self.count
        return self.qpkt(pkt)

@native
def schedule(s: Sched) -> None:
    t: Task | None = s.tasks
    while t is not None:
        if t.holding or (not t.pending and t.waiting):
            t = t.link
        else:
            t = t.run_task()

@native
def once() -> tuple[int, int]:
    s = Sched()
    Idle(IDLE, 0, None, False, s)
    w = Packet(None, 0, KWORK)
    w = Packet(w, 0, KWORK)
    Worker(WORKER, 1000, w, True, s)
    w = Packet(None, DEVA, KDEV)
    w = Packet(w, DEVA, KDEV)
    w = Packet(w, DEVA, KDEV)
    Handler(HANDLERA, 2000, w, True, s)
    w = Packet(None, DEVB, KDEV)
    w = Packet(w, DEVB, KDEV)
    w = Packet(w, DEVB, KDEV)
    Handler(HANDLERB, 3000, w, True, s)
    Device(DEVA, 4000, None, True, s)
    Device(DEVB, 5000, None, True, s)
    schedule(s)
    return (s.holds, s.qpkts)

@native
def run():
    for _ in range(9):
        once()
    return once()
