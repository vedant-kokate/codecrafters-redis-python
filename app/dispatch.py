"""Command table, per-connection request handling and dispatch."""

from app.auth import handle_acl, handle_auth, pre_auth, startup_auth
from app.basics import handle_get_with_expiry, handle_incr, handle_keys, handle_ping, handle_set_with_expiry, handle_type
from app.bitmaps import handle_bitcount, handle_bitop, handle_getbit, handle_setbit, handle_strlen
from app.geo import handle_geoadd, handle_geodist, handle_geopos, handle_geosearch
from app.lists import handle_blpop, handle_llen, handle_lpop, handle_lpush, handle_lrange, handle_rpush
from app.persistence import aof, handle_config
from app.pubsub import handle_publish, handle_subscribe, handle_unsubscribe
from app.replication import handle_info, handle_psync, handle_replconf, handle_wait
from app.resp import bulk, split_commands
from app.sorted_sets import handle_zadd, handle_zcard, handle_zrange, handle_zrank, handle_zrem, handle_zscore
from app.state import client_subscriptions, server
from app.streams import handle_xadd, handle_xrange, handle_xread
from app.transactions import handle_discard, handle_exec, handle_multi, handle_unwatch, handle_watch

COMMAND_HANDLERS = {
    "PING": lambda conn, parts, transaction: (handle_ping(conn), False),
    "ECHO": lambda conn, parts, transaction: (bulk(parts[4]), False),
    "SET": lambda conn, parts, transaction: (handle_set_with_expiry(parts), False),
    "GET": lambda conn, parts, transaction: (handle_get_with_expiry(parts), False),
    "RPUSH": lambda conn, parts, transaction: (handle_rpush(parts), False),
    "LRANGE": lambda conn, parts, transaction: (handle_lrange(parts), False),
    "LPUSH": lambda conn, parts, transaction: (handle_lpush(parts), False),
    "LLEN": lambda conn, parts, transaction: (handle_llen(parts), False),
    "LPOP": lambda conn, parts, transaction: (handle_lpop(parts), False),
    "BLPOP": lambda conn, parts, transaction: (handle_blpop(parts), False),
    "TYPE": lambda conn, parts, transaction: (handle_type(parts), False),
    "XADD": lambda conn, parts, transaction: (handle_xadd(parts), False),
    "XRANGE": lambda conn, parts, transaction: (handle_xrange(parts), False),
    "XREAD": lambda conn, parts, transaction: (handle_xread(parts), False),
    "INCR": lambda conn, parts, transaction: (handle_incr(parts), False),
    "MULTI": lambda conn, parts, transaction: (handle_multi(conn, transaction), False),
    "EXEC": lambda conn, parts, transaction: (handle_exec(conn, transaction), False),
    "DISCARD": lambda conn, parts, transaction: (handle_discard(conn, transaction), False),
    "WATCH": lambda conn, parts, transaction: (handle_watch(conn, parts, transaction), False),
    "UNWATCH": lambda conn, parts, transaction: (handle_unwatch(conn, transaction), False),
    "INFO": lambda conn, parts, transaction: (handle_info(conn, parts), False),
    "PSYNC": lambda conn, parts, transaction: (handle_psync(conn, parts), False),
    "WAIT": lambda conn, parts, transaction: (handle_wait(parts), False),
    "CONFIG": lambda conn, parts, transaction:(handle_config(parts), False),
    "KEYS":  lambda conn, parts, transaction:(handle_keys(parts), False),
    "SUBSCRIBE": lambda conn, parts, transaction: (handle_subscribe(conn, parts), False),
    "UNSUBSCRIBE": lambda conn, parts, transaction: (handle_unsubscribe(conn, parts), False),
    "PUBLISH": lambda conn, parts, transaction: (handle_publish(conn, parts), False),
    "ZADD": lambda conn, parts, transaction: (handle_zadd(parts), False), 
    "ZRANK": lambda conn, parts, transactions: (handle_zrank(parts), False),
    "ZRANGE": lambda conn, parts, transactions: (handle_zrange(parts), False),
    "ZCARD": lambda conn, parts, transactions: (handle_zcard(parts), False),
    "ZSCORE": lambda conn, parts, transactions: (handle_zscore(parts), False),
    "ZREM": lambda conn, parts, transactions: (handle_zrem(parts), False),
    "GEOADD": lambda conn, parts, transactions: (handle_geoadd(parts), False),
    "GEOPOS": lambda conn, parts, transactions: (handle_geopos(parts), False),
    "GEODIST": lambda conn, parts, transactions: (handle_geodist(parts), False),
    "GEOSEARCH": lambda conn, parts, transactions: (handle_geosearch(parts), False),
    "ACL": lambda conn, parts, transactions: (handle_acl(parts), False),
    "AUTH": lambda conn, parts, transactions: (handle_auth(conn, parts), False),
    "SETBIT": lambda conn, parts, transactions: (handle_setbit(parts), False),
    "GETBIT": lambda conn, parts, transactions: (handle_getbit(parts), False),
    "STRLEN": lambda conn, parts, transactions: (handle_strlen(parts), False),
    "BITCOUNT": lambda conn, parts, transactions: (handle_bitcount(parts), False),
    "BITOP": lambda conn, parts, transactions: (handle_bitop(parts), False),
}


def parse_command(conn, data, transaction, is_master=False):
    parts = data.decode().split("\r\n")
    command = parts[2].upper()
    if command != "AUTH" and not pre_auth(conn, parts):
        return b"-NOAUTH Authentication required.\r\n", False
        
    if transaction["in_multi"] and command not in ("EXEC", "DISCARD", "MULTI", "WATCH", "UNWATCH"):
        transaction["queue"].append(parts)
        return b"+QUEUED\r\n", False

    is_subcription_mode = client_subscriptions.get(conn) is not None and len(client_subscriptions[conn]) > 0
    if is_subcription_mode and command not in ("SUBSCRIBE", "UNSUBSCRIBE", "PSUBSCRIBE", "PUNSUBSCRIBE", "PING", "QUIT"):
        return f"-ERR Can't execute '{command.lower()}': only (P|S)SUBSCRIBE / (P|S)UNSUBSCRIBE / PING / QUIT / RESET are allowed in this context\r\n".encode(), False
    
    if command == "REPLCONF":
        response = handle_replconf(conn, parts)
        override = parts[4].upper() == "GETACK"
    else:
        handler = COMMAND_HANDLERS.get(command)
        if not handler:
            print(f"Unknown command: {command}")
            return None, False
        response, override = handler(conn, parts, transaction)

    if is_master and command != "PSYNC":
        server["offset"] += len(data)
    if command in ("SET", "RPUSH", "LPUSH", "LPOP", "BLPOP", "XADD", "INCR"):
        aof(parts)
    return response, override


def handle_data(conn, data, transaction, is_master):
    print(f"RECEIVED FROM {'MASTER' if is_master else 'CLIENT'}: {data!r}")

    if is_master:
        commands = split_commands(data)
        print(f"Split into {len(commands)} command(s): {[cmd.decode() for cmd in commands]}")
        for command in commands:
            response, should_respond = parse_command(conn, command, transaction, is_master=True)
            if should_respond and response:
                conn.sendall(response)
    else:
        response, _ = parse_command(conn, data, transaction, is_master=False)
        if response:
            conn.sendall(response)


def handle(conn):
    transaction = {
        "in_multi": False,
        "queue": [],
        "watched_keys": {}
    }
    is_master = conn == server["master_conn"]
    startup_auth(conn)
    while True:
        data = conn.recv(1024)
        if not data:
            break
        handle_data(conn, data, transaction, is_master)
