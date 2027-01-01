"""Richards: OS task scheduler. Polymorphic calls, linked structures, small ints."""
IDLE = 1
WORKER = 2
HANDLERA = 3
HANDLERB = 4
DEVA = 5
DEVB = 6
KDEV = 1000
KWORK = 1001

class Packet:

    def __init__(self, link, ident, kind):
        self.link = link
        self.ident = ident
        self.kind = kind
        self.datum = 0
        self.data = [0] * 4

def append_to(pkt, lst):
    pkt.link = None
    if lst is None:
        return pkt
    p = lst
    while p.link is not None:
        p = p.link
    p.link = pkt
    return lst

class Task:

    def __init__(self, ident, pri, inp, waiting, s):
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

    def fn(self, pkt):
        return None

    def add_packet(self, p, old):
        if self.inp is None:
            self.inp = p
            self.pending = True
            if self.pri > old.pri:
                return self
        else:
            append_to(p, self.inp)
        return old

    def run_task(self):
        msg = None
        if self.pending and self.waiting and (not self.holding):
            msg = self.inp
            self.inp = msg.link
            self.waiting = False
            self.pending = self.inp is not None
        return self.fn(msg)

    def wait_task(self):
        self.waiting = True
        return self

    def hold(self):
        self.s.holds += 1
        self.holding = True
        return self.link

    def release(self, i):
        t = self.s.table[i]
        t.holding = False
        if t.pri > self.pri:
            return t
        return self

    def qpkt(self, pkt):
        t = self.s.table[pkt.ident]
        self.s.qpkts += 1
        pkt.link = None
        pkt.ident = self.ident
        return t.add_packet(pkt, self)

class Sched:

    def __init__(self):
        self.tasks = None
        self.table = [None] * 10
        self.holds = 0
        self.qpkts = 0

class Device(Task):

    def __init__(self, i, p, w, waiting, s):
        Task.__init__(self, i, p, w, waiting, s)
        self.pend = None

    def fn(self, pkt):
        if pkt is None:
            pkt = self.pend
            if pkt is None:
                return self.wait_task()
            self.pend = None
            return self.qpkt(pkt)
        self.pend = pkt
        return self.hold()

class Handler(Task):

    def __init__(self, i, p, w, waiting, s):
        Task.__init__(self, i, p, w, waiting, s)
        self.work = None
        self.dev = None

    def fn(self, pkt):
        if pkt is not None:
            if pkt.kind == KWORK:
                self.work = append_to(pkt, self.work)
            else:
                self.dev = append_to(pkt, self.dev)
        work = self.work
        if work is None:
            return self.wait_task()
        count = work.datum
        if count >= 4:
            self.work = work.link
            return self.qpkt(work)
        dev = self.dev
        if dev is None:
            return self.wait_task()
        self.dev = dev.link
        dev.datum = work.data[count]
        work.datum = count + 1
        return self.qpkt(dev)

class Idle(Task):

    def __init__(self, i, p, w, waiting, s):
        Task.__init__(self, i, p, w, waiting, s)
        self.control = 1
        self.count = 10000

    def fn(self, pkt):
        self.count -= 1
        if self.count == 0:
            return self.hold()
        if self.control & 1 == 0:
            self.control //= 2
            return self.release(DEVA)
        self.control = self.control // 2 ^ 53256
        return self.release(DEVB)

class Worker(Task):

    def __init__(self, i, p, w, waiting, s):
        Task.__init__(self, i, p, w, waiting, s)
        self.dest = HANDLERA
        self.count = 0

    def fn(self, pkt):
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

def schedule(s):
    t = s.tasks
    while t is not None:
        if t.holding or (not t.pending and t.waiting):
            t = t.link
        else:
            t = t.run_task()

def once():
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

def run():
    for _ in range(9):
        once()
    return once()
