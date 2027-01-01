"""PyTorch on the processor: autograd, a small transformer trained, fx, torch.compile, export, saving."""
import io
import torch, torch.nn as nn, torch.nn.functional as F, torch.fx
from torch.utils.data import DataLoader, TensorDataset

torch.manual_seed(0)
torch.set_num_threads(1)
torch.set_printoptions(precision=4, sci_mode=False)


class Block(nn.Module):
    def __init__(self, d, h):
        super().__init__()
        self.h, self.q, self.o = h, nn.Linear(d, 3 * d), nn.Linear(d, d)
        self.n1, self.n2 = nn.LayerNorm(d), nn.LayerNorm(d)
        self.ff = nn.Sequential(nn.Linear(d, 4 * d), nn.GELU(), nn.Linear(4 * d, d))

    def forward(self, x):
        b, t, d = x.shape
        q, k, v = self.q(self.n1(x)).view(b, t, 3, self.h, d // self.h).permute(2, 0, 3, 1, 4)
        x = x + self.o(F.scaled_dot_product_attention(q, k, v, is_causal=True).transpose(1, 2).reshape(b, t, d))
        return x + self.ff(self.n2(x))


class Model(nn.Module):
    def __init__(self, vocab=17, d=32):
        super().__init__()
        self.e, self.p = nn.Embedding(vocab, d), nn.Parameter(torch.randn(12, d) * .02)
        self.blocks = nn.ModuleList(Block(d, 4) for _ in range(2))
        self.out = nn.Linear(d, vocab)

    def forward(self, x):
        x = self.e(x) + self.p
        for b in self.blocks:
            x = b(x)
        return self.out(x)


x = torch.randint(0, 17, (512, 12))
y = (x + x.roll(1, 1)) % 17
y[:, 0] = x[:, 0]
m = Model()
opt = torch.optim.AdamW(m.parameters(), 3e-3)
sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, 40)
for epoch in range(5):
    for a, b in DataLoader(TensorDataset(x, y), 64, shuffle=True):
        loss = F.cross_entropy(m(a).flatten(0, 1), b.flatten())
        opt.zero_grad()
        loss.backward()
        nn.utils.clip_grad_norm_(m.parameters(), 1.)
        opt.step()
        sched.step()
    print(epoch, f"{loss.item():.6f}", f"{sched.get_last_lr()[0]:.6f}")
print(sum(p.numel() for p in m.parameters()), m)


class Cube(torch.autograd.Function):
    @staticmethod
    def forward(ctx, x):
        ctx.save_for_backward(x)
        return x ** 3

    @staticmethod
    def backward(ctx, g):
        return g * 3 * ctx.saved_tensors[0] ** 2


z = torch.linspace(-1, 1, 5, dtype=torch.double, requires_grad=True)
print(torch.autograd.gradcheck(Cube.apply, z), torch.func.vmap(torch.func.grad(lambda t: t.sin() * t))(z.detach()))
print(torch.func.jacrev(lambda t: t.outer(t).sum(0))(z.detach()), torch.func.hessian(lambda t: (t ** 3).sum())(z.detach()).diag())
buf = io.BytesIO()
torch.save(m.state_dict(), buf)
buf.seek(0)
m2 = Model()
print(m2.load_state_dict(torch.load(buf)), torch.equal(m2(x), m(x)))
g = torch.fx.symbolic_trace(nn.Sequential(nn.Linear(4, 8), nn.ReLU(), nn.Linear(8, 2)))
print(g.graph, g.code)
c = torch.compile(m2, backend="eager")
print(torch.allclose(c(x), m(x)))
ep = torch.export.export(m2, (x[:2],))
print(len(list(ep.graph.nodes)), torch.allclose(ep.module()(x[:2]), m(x[:2])))


@torch.jit.script
def loop(n: int, t: torch.Tensor):
    for i in range(n):
        if i % 2:
            t = t + i
        else:
            t = t * 2
    return t


print(loop(6, torch.ones(2)))
with torch.no_grad(), torch.autocast("cpu", torch.bfloat16):
    print(m(x).dtype, [t.shape for t in torch.einsum("bik,bjk->bij", m(x).float(), m(x).float()).split(200)])
try:
    m(x[:, :3])
except RuntimeError as e:
    print(e)
