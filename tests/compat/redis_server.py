"""pytest plugin: a server that speaks the Redis protocol on the usual port, for redis-py's own tests (inside suite.py's private network)."""
import threading


def pytest_configure(config):
    from fakeredis import TcpFakeServer
    server = TcpFakeServer(("127.0.0.1", 6379), server_type="redis")
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
