"""Entry point: command-line flags, server socket and the accept loop."""

import argparse
import socket
import threading

from app.dispatch import handle
from app.persistence import set_server
from app.replication import replication_handling

def handle_startup_params():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=6379)
    parser.add_argument("--replicaof")
    parser.add_argument("--dir")
    parser.add_argument("--dbfilename")

    parser.add_argument("--appendonly")
    parser.add_argument("--appenddirname")
    parser.add_argument("--appendfilename")
    parser.add_argument("--appendfsync")
    

    return parser.parse_args()


def main():
    args = handle_startup_params()

    threading.Thread(target=replication_handling, args=(args,), daemon=True).start()

    with socket.create_server(("localhost", args.port), reuse_port=True) as server_socket:
        set_server(args)
        while True:
            connection, _ = server_socket.accept()
            threading.Thread(target=handle, args=(connection,)).start()


if __name__ == "__main__":
    main()
