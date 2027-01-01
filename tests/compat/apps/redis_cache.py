"""redis-py against a server speaking the real protocol over TCP (fakeredis), plain, pipelined, scripted, asynchronous."""
import asyncio, threading
import redis, redis.asyncio
from fakeredis import TcpFakeServer

srv = TcpFakeServer(("127.0.0.1", 0), server_type="redis")
port = srv.server_address[1]
srv.daemon_threads = True
threading.Thread(target=srv.serve_forever, daemon=True).start()
r = redis.Redis(port=port, decode_responses=True)
print(r.ping(), r.set("a", 1), r.incrby("a", 41), r.get("a"))
with r.pipeline() as p:
    for i in range(200):
        p.hset("h", f"k{i}", i * i)
        p.zadd("z", {f"m{i}": i % 17})
        p.rpush("l", i)
    print(sum(x for x in p.execute() if isinstance(x, int)))
print(r.hget("h", "k12"), r.hlen("h"), r.zrange("z", 0, 5, withscores=True), r.lrange("l", -3, -1))
print(sorted(r.scan_iter("*")), r.type("z"), r.exists("nope"), r.expire("a", 100), 0 < r.ttl("a") <= 100)
try:
    r.lpush("a", 1)
except redis.ResponseError as e:
    print("error", e)


async def main():
    c = redis.asyncio.Redis(port=port)
    await asyncio.gather(*(c.set(f"x{i}", i) for i in range(50)))
    print(sum(int(v) for v in await c.mget([f"x{i}" for i in range(50)])))
    await c.aclose()

asyncio.run(main())
