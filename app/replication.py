"""Primary and replica sides of replication, offsets and WAIT."""

import base64
import socket
import threading
import time

from app.resp import array, bulk, integer
from app.state import replica_ack_cond, replica_acks, replicas, replicas_lock, server

EMPTY_RBD_FILE_64 = "UkVESVMwMDEx+glyZWRpcy12ZXIFNy4yLjD6CnJlZGlzLWJpdHPAQPoFY3RpbWXCbQi8ZfoIdXNlZC1tZW3CsMQQAPoIYW9mLWJhc2XAAP/wbjv+wP9aog=="


def handle_info(conn, parts):
    response = ["# Replication", "role:"+server["role"],"master_replid:"+"8371b4fb1155b71f4a04d3e1bc3e18c4a990aeeb", "master_repl_offset:"+"0"]
    return bulk("\r\n".join(response))


def handle_psync(conn, parts):
    rdb = base64.b64decode(EMPTY_RBD_FILE_64)
    with replicas_lock:
        replicas.append(conn)
    with replica_ack_cond:
        replica_acks[conn] = 0
    return (b"+FULLRESYNC 8371b4fb1155b71f4a04d3e1bc3e18c4a990aeeb 0\r\n"
            + f"${len(rdb)}\r\n".encode()
            + rdb
            )


def check_replica_sync(target_offset, num_replicas, timeout_seconds):
    with replicas_lock:
        current_replicas = list(replicas)

    if target_offset == 0:
        return len(current_replicas)

    for replica in current_replicas:
        try:
            replica.sendall(array(3) + bulk("REPLCONF") + bulk("GETACK") + bulk("*"))
        except Exception as e:
            print(f"Error sending GETACK to replica: {e}")

    end = time.time() + timeout_seconds
    with replica_ack_cond:
        while True:
            synced = sum(
                1 for r in current_replicas
                if replica_acks.get(r, 0) >= target_offset
            )
            if synced >= num_replicas:
                return synced
            remaining = end - time.time()
            if remaining <= 0:
                return synced
            replica_ack_cond.wait(timeout=remaining)


def handle_wait(parts):
    num_replicas = int(parts[4])
    timeout_ms = int(parts[6])
    synced = check_replica_sync(server["offset"], num_replicas, timeout_ms / 1000)
    return integer(synced)


def propogate_to_replicas(data):
    command = data[2::2]
    payload = array(len(command)) + b"".join(bulk(cmd) for cmd in command)
    with replicas_lock:
        for replica in replicas:
            try:
                replica.sendall(payload)
            except Exception as e:
                print(f"Error sending data to replica: {e}")
    if server["role"] == "master":
        server["offset"] += len(payload)


def handle_replconf(conn, parts):
    print(f"Received REPLCONF: {parts}")

    if parts[4].upper() == "GETACK":
        return array(3) + bulk("REPLCONF") + bulk("ACK") + bulk(str(server["offset"]))

    if parts[4].upper() == "ACK":
        offset = int(parts[6])
        with replica_ack_cond:
            replica_acks[conn] = offset
            replica_ack_cond.notify_all()
        return None  # real Redis never replies to REPLCONF ACK

    return b"+OK\r\n"


def replication_handling(args):
    from app.dispatch import handle_data
    args_replicaof = args.replicaof
    if not args_replicaof:
        return
    server["role"] = "slave"
    master_host, master_port = args_replicaof.split(" ")
    master = socket.create_connection((master_host, int(master_port)))

    buf = b""

    def recv_more():
        nonlocal buf
        chunk = master.recv(4096)
        if not chunk:
            raise ConnectionError("master closed connection")
        buf += chunk

    def read_line():
        nonlocal buf
        while b"\r\n" not in buf:
            recv_more()
        line, buf_rest = buf.split(b"\r\n", 1)
        buf = buf_rest
        return line

    def read_exact(n):
        nonlocal buf
        while len(buf) < n:
            recv_more()
        data, buf_rest = buf[:n], buf[n:]
        buf = buf_rest
        return data

    master.sendall(array(1) + bulk("PING"))
    read_line()  # +PONG

    master.sendall(array(3) + bulk("REPLCONF") + bulk("listening-port") + bulk(str(args.port)))
    read_line()  # +OK

    master.sendall(array(3) + bulk("REPLCONF") + bulk("capa") + bulk("psync2"))
    read_line()  # +OK

    master.sendall(array(3) + bulk("PSYNC") + bulk("?") + bulk("-1"))
    fullresync_line = read_line()
    print(f"PSYNC response: {fullresync_line}")

    rdb_header = read_line()          # e.g. b"$88"
    rdb_len = int(rdb_header[1:])
    rdb = read_exact(rdb_len)
    print(f"RDB: {rdb!r}")

    server["master_conn"] = master

    transaction = {"in_multi": False, "queue": [], "watched_keys": {}}
    # Any bytes already buffered past the RDB (e.g. GETACK/SET that arrived
    # in the same packet) must still be processed, not dropped.
    if buf:
        handle_data(master, buf, transaction, is_master=True)

    def replica_loop():
        while True:
            data = master.recv(1024)
            if not data:
                break
            handle_data(master, data, transaction, is_master=True)

    threading.Thread(target=replica_loop, daemon=True).start()
