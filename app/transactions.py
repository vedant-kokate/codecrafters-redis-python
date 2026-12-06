"""MULTI / EXEC / DISCARD and optimistic locking with WATCH."""

from app.resp import array
from app.state import get_key_version

def handle_multi(conn, transaction):
    transaction["in_multi"] = True
    transaction["queue"] = []
    return b"+OK\r\n"


def handle_exec(conn, transaction):
    from app.dispatch import parse_command
    if not transaction["in_multi"]:
        return b"-ERR EXEC without MULTI\r\n"

    for key, watched_version in transaction["watched_keys"].items():
        if get_key_version(key) != watched_version:
            transaction["in_multi"] = False
            transaction["queue"].clear()
            transaction["watched_keys"].clear()

            return b"*-1\r\n"

    transaction["in_multi"] = False

    responses = []

    for parts in transaction["queue"]:
        response, _ = parse_command(
            conn,
            ("\r\n".join(parts) + "\r\n").encode(),
            transaction,
        )
        responses.append(response)

    transaction["queue"].clear()
    transaction["watched_keys"].clear()

    return array(len(responses)) + b"".join(responses)


def handle_discard(conn, transaction):
    if not transaction["in_multi"]:
        return b"-ERR DISCARD without MULTI\r\n"

    transaction["in_multi"] = False
    transaction["queue"].clear()
    transaction["watched_keys"].clear()

    return b"+OK\r\n"


def handle_watch(conn, parts, transaction):
    if transaction["in_multi"]:
        return b"-ERR WATCH inside MULTI is not allowed\r\n"

    keys = parts[4::2]

    for key in keys:
        transaction["watched_keys"][key] = get_key_version(key)

    return b"+OK\r\n"


def handle_unwatch(conn, transaction):
    transaction["watched_keys"].clear()
    return b"+OK\r\n"
