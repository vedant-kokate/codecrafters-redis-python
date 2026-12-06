"""PING, strings with expiry, INCR, TYPE and KEYS."""

import time

from app.replication import propogate_to_replicas
from app.resp import array, bulk, integer
from app.state import client_subscriptions, global_store, increment_key_version

def handle_ping(conn):
    is_subscription_mode = len(client_subscriptions.get(conn, set())) > 0
    if not is_subscription_mode:
        return b"+PONG\r\n"
    return array(2) + bulk("pong") + bulk("")


def handle_get_with_expiry(parts):
    key = parts[4]
    value, expiry_time = global_store.get(key, (None, None))
    if value is None:
        return b"$-1\r\n"
    if expiry_time is not None and time.time() > expiry_time:
        del global_store[key]
        return b"$-1\r\n"
    return bulk(value)


def handle_set_with_expiry(parts):
    key = parts[4]
    value = parts[6]
    if len(parts) >= 10 and parts[8].upper() == "PX":
        try:
            expiry_time = time.time() + int(parts[10]) / 1000  # Convert milliseconds to seconds
            global_store[key] = (value, expiry_time)
            increment_key_version(key)
            propogate_to_replicas(parts)
        except ValueError:
            print(f"Invalid expiry time: {parts[10]}")
    else:
        global_store[key] = (value, None)
        increment_key_version(key)
        propogate_to_replicas(parts)
    return b"+OK\r\n"


def handle_type(parts):
    key = parts[4]

    if key not in global_store:
        return b"+none\r\n"

    value = global_store[key]

    if isinstance(value, list):
        if all(isinstance(item, dict) and "id" in item for item in value):
            return b"+stream\r\n"
        else:
            return b"+list\r\n"
    else:
        return b"+string\r\n"


def handle_incr(parts):
    key = parts[4]
    value, expiry_time = global_store.get(key, (None, None))
    if value is None:
        new_value = 1
    else:
        try:
            new_value = int(value) + 1
        except ValueError:
            return b"-ERR value is not an integer or out of range\r\n"
    global_store[key] = (str(new_value), expiry_time)
    increment_key_version(key)
    return integer(new_value)


def handle_keys(parts):
    search = parts[4]
    return array(len(global_store)) + b"".join(bulk(key) for key in global_store.keys() if search == "*" or search in key)
