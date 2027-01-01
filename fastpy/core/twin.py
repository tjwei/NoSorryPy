"""A loop gets a twin for the rest of its rounds after something unexpected.

    for x in range(1, w):                       `G[x, y]` is fast if G is exactly an Array2D.  Otherwise Python does it, and may change anything meanwhile.
        s += G[x, y]                            Then the loop goes on, so that the class of G, its width, its list must be looked at again in each round.

With a twin, the way through Python does not come back: the rest of the rounds run in a copy of the loop, which has all ways in it.  What is left of the first one has no unknown
calls, and LLVM can take out of it what does not change.

Theorem (theorems/library/twin.lean): a program in which some blocks have copies, and each jump may go to the block or to its copy, does the same as before."""
import os

from .ir import Block, Temp
from .passes import loops_of
from .push import clone, succ

ON = os.environ.get("FASTPY_TWIN") != "off"
LARGE = 600                                          # instructions in the loop, without those for what is unexpected: they are not needed twice
GROWS = 3000                                         # instructions that the twins of a function may add


def size(blocks):
    return sum(len(b.ins) + 1 for b in blocks)


def own(f, b):
    """Gives the block b temporaries of its own"""
    to = {}

    def other(a):
        return tuple(map(other, a)) if isinstance(a, tuple) else to[a.n] if isinstance(a, Temp) else a
    for i in [*b.ins, b.term]:
        i.args = [other(a) for a in i.args]
        if i.dst is not None:
            to[i.dst.n] = i.dst = f.temp(i.dst.ty)


def twins(f):
    """-> how many loops of f got one"""
    if not ON or f.entry or not f.blocks:
        return 0
    n, room, done = 0, GROWS, set()
    f.ntemps = max([f.ntemps, *(i.dst.n for b in f.blocks for i in b.ins if i.dst is not None)])
    while (found := loops_of(f)) is not None:
        loops = {id(l[0]): l for ls in found.values() for l in ls}
        inner = [l for l in loops.values() if not any(id(o[0]) in l[1] and o is not l for o in loops.values())]
        for head, inside, _ in sorted(inner, key=lambda l: l[0].name):
            blocks = [b for b in f.blocks if id(b) in inside]
            odd = {id(b) for b in blocks if b.cold or b.rare}
            if head.name not in done and odd and id(head) not in odd and (grows := size(b for b in blocks if id(b) not in odd)) <= min(LARGE, room):
                break
        else:
            return n
        n += 1
        new, _ = clone(blocks, f"$t{n}")
        for b in blocks:
            t = new[id(b)]
            t.rare = b.rare
            own(f, t)
            if id(b) not in odd:                     # the loop: what is unexpected happens in the twin
                for i in [*b.ins, b.term]:
                    if id(i.err) in odd:
                        i.err = new[id(i.err)]
                b.term.args = [new[id(a)] if id(a) in odd else a for a in b.term.args]
        done |= {head.name, new[id(head)].name}
        room -= grows
        f.blocks += new.values()
        reached, todo = {id(f.blocks[0])}, [f.blocks[0]]
        while todo:
            for a in succ(todo.pop()):
                if id(a) not in reached:
                    reached.add(id(a))
                    todo.append(a)
        f.blocks = [b for b in f.blocks if id(b) in reached]           # (something outside the loop may still go to what is unexpected in it)
    return n
