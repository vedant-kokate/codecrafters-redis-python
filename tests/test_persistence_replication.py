import shutil
import subprocess
import time

import pytest

from conftest import free_port


def wait_for(check, timeout=5):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return False


def test_replica_receives_writes_and_wait_counts_it(start_server, tmp_path):
    primary = start_server("--dir", str(tmp_path))
    replica = start_server("--dir", str(tmp_path), "--replicaof", f"localhost {primary.port}")
    p, rep = primary.client(), replica.client()

    assert wait_for(lambda: p("WAIT", "1", "100") == 1)
    assert p("SET", "k", "v") == "OK"
    assert wait_for(lambda: rep("GET", "k") == "v")
    assert p("WAIT", "1", "1000") == 1
    assert rep("INFO", "replication").splitlines()[1] == "role:slave"


def test_aof_survives_restart(start_server, tmp_path):
    args = ("--dir", str(tmp_path), "--appendonly", "yes", "--appendfsync", "always")
    first = start_server(*args)
    c = first.client()
    c("SET", "k", "v")
    c("RPUSH", "l", "a", "b")
    c("INCR", "n")
    first.stop()

    second = start_server(*args)
    c = second.client()
    assert c("GET", "k") == "v"
    assert c("LRANGE", "l", "0", "-1") == ["a", "b"]
    assert c("GET", "n") == "1"


@pytest.mark.skipif(shutil.which("redis-server") is None, reason="needs a real redis-server")
def test_loads_rdb_written_by_real_redis(start_server, tmp_path):
    port = free_port()
    real = subprocess.Popen(
        ["redis-server", "--port", str(port), "--dir", str(tmp_path), "--dbfilename", "dump.rdb",
         "--save", "", "--appendonly", "no", "--rdbcompression", "no"],
        stdout=subprocess.DEVNULL,
    )
    try:
        cli = ["redis-cli", "-p", str(port)]
        assert wait_for(lambda: subprocess.run(cli + ["PING"], capture_output=True).stdout == b"PONG\n")
        subprocess.run(cli + ["SET", "greeting", "hello"], check=True, capture_output=True)
        subprocess.run(cli + ["SET", "later", "x", "PX", "600000"], check=True, capture_output=True)
        subprocess.run(cli + ["SAVE"], check=True, capture_output=True)
    finally:
        real.kill()
        real.wait()

    c = start_server("--dir", str(tmp_path), "--dbfilename", "dump.rdb").client()
    assert c("GET", "greeting") == "hello"
    assert c("GET", "later") == "x"
    assert c("CONFIG", "GET", "dbfilename") == ["dbfilename", "dump.rdb"]


def test_config_get_unknown_parameter_returns_empty(server):
    c = server.client()
    assert c("CONFIG", "GET", "save") == []
    assert c("PING") == "PONG"
