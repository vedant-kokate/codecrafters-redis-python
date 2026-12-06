"""Start the server as a real process and talk RESP to it over TCP.

The tests are black-box on purpose: they only use the wire protocol, so
they keep working however the code inside app/ is organised.
"""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def free_port():
    with socket.socket() as s:
        s.bind(("localhost", 0))
        return s.getsockname()[1]


def encode(*args):
    out = b"*%d\r\n" % len(args)
    for arg in args:
        data = arg if isinstance(arg, bytes) else str(arg).encode()
        out += b"$%d\r\n%s\r\n" % (len(data), data)
    return out


class Client:
    def __init__(self, port):
        self.sock = socket.create_connection(("localhost", port), timeout=5)
        self.buf = b""

    def _line(self):
        while b"\r\n" not in self.buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise ConnectionError("server closed the connection")
            self.buf += chunk
        line, self.buf = self.buf.split(b"\r\n", 1)
        return line

    def _exact(self, n):
        while len(self.buf) < n + 2:
            self.buf += self.sock.recv(4096)
        data, self.buf = self.buf[:n], self.buf[n + 2:]
        return data

    def read(self):
        line = self._line()
        kind, rest = line[:1], line[1:]
        if kind == b"+":
            return rest.decode()
        if kind == b"-":
            return Error(rest.decode())
        if kind == b":":
            return int(rest)
        if kind == b"$":
            n = int(rest)
            return None if n == -1 else self._exact(n).decode("latin-1")
        if kind == b"*":
            n = int(rest)
            return None if n == -1 else [self.read() for _ in range(n)]
        raise ValueError(f"unexpected reply {line!r}")

    def send(self, *args):
        self.sock.sendall(encode(*args))

    def __call__(self, *args):
        self.send(*args)
        return self.read()

    def close(self):
        self.sock.close()


class Error(str):
    """An error reply, so tests can tell `-ERR x` from `+x`."""


class Server:
    def __init__(self, *args, cwd=None):
        self.port = free_port()
        env = dict(os.environ, PYTHONPATH=str(ROOT))
        self.proc = subprocess.Popen(
            [sys.executable, "-m", "app.main", "--port", str(self.port), *args],
            cwd=cwd or ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.clients = []
        deadline = time.time() + 10
        while True:
            try:
                socket.create_connection(("localhost", self.port), timeout=0.2).close()
                break
            except OSError:
                if time.time() > deadline or self.proc.poll() is not None:
                    raise RuntimeError("server did not start")
                time.sleep(0.05)

    def client(self):
        c = Client(self.port)
        self.clients.append(c)
        return c

    def stop(self):
        for c in self.clients:
            c.close()
        self.proc.kill()
        self.proc.wait()


@pytest.fixture
def start_server(tmp_path):
    servers = []

    def start(*args):
        args = args or ("--dir", str(tmp_path))
        s = Server(*args)
        servers.append(s)
        return s

    yield start
    for s in servers:
        s.stop()


@pytest.fixture
def server(start_server):
    return start_server()


@pytest.fixture
def r(server):
    return server.client()
