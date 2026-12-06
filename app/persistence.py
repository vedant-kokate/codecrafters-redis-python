"""RDB loading, the append-only file and CONFIG GET."""

import os
from pathlib import Path

from app.resp import array, bulk, split_commands
from app.state import global_store, server

def handle_config(parts):
    command = parts[2::2]
    param = command[2]
    value = server.get(param)
    if not isinstance(value, str):
        # Unknown (or internal, non-config) parameter: real Redis replies with an empty array.
        return array(0)
    return array(2) + bulk(param) + bulk(value)


def get_aof_file_path(manifest_path):
    manifest = manifest_path.read_text().splitlines()
    aof_file = next(
        line.split()[1]
        for line in manifest
        if "type i" in line
    )
    return manifest_path.parent / aof_file


def aof(parts):
    if server["appendonly"].lower() != "yes":
        return

    path = Path(server["dir"]) / server["appenddirname"]
    manifest = path / f"{server['appendfilename']}.manifest"

    aof_file = get_aof_file_path(manifest)

    s = parts[2::2]
    print("File path:",path/aof_file)
    with open(path / aof_file, "ab") as f:
        f.write(array(len(s)) + b"".join(bulk(k) for k in s))
        if server["appendfsync"].lower() == "always":
            f.flush()
            os.fsync(f.fileno())


def read_string(data, i):
    n = data[i]
    return data[i + 1:i + 1 + n].decode(), i + 1 + n


def load_rdb(data):
    i = data.index(b"\xfe") + 5

    while data[i] != 0xff:
        expiry = None

        if data[i] == 0xfc:
            expiry = int.from_bytes(data[i + 1:i + 9], "little") / 1000
            i += 9
        elif data[i] == 0xfd:
            expiry = int.from_bytes(data[i + 1:i + 5], "little")
            i += 5

        i += 1  # value type
        key, i = read_string(data, i)
        value, i = read_string(data, i)

        global_store[key] = (value, expiry)


def load_aof_files(path):
    from app.dispatch import parse_command
    manifest_path = path / f"{server['appendfilename']}.manifest"
    if not manifest_path.exists():
        print(f"No manifest file found at {manifest_path}, skipping AOF loading")
        return
    aof_file_path = get_aof_file_path(manifest_path)

    if not aof_file_path.exists():
        print(f"No AOF file found at {aof_file_path}, skipping AOF loading")
        return
    
    with open(aof_file_path, "rb") as f:
        data = f.read()
        commands = split_commands(data)
        for command in commands:
            parse_command(None, command, {"in_multi": False, "queue": [], "watched_keys": {}}, is_master=True)


def set_server(args):
    server["dir"] = args.dir or "/app"
    server["dbfilename"] = args.dbfilename or "dump.rdb"

    server["appendonly"] = args.appendonly or "no"
    server["appenddirname"] = args.appenddirname or "appendonlydir"
    server["appendfilename"] = args.appendfilename or "appendonly.aof"
    server["appendfsync"] = args.appendfsync or "everysec"

    if server["appendonly"] == "yes":
        path = Path(server["dir"]) / server["appenddirname"]
        if path.exists() and path.is_dir():
            load_aof_files(path)
        else:
            path.mkdir(parents=True, exist_ok=True) 

            aof = path / f"{server['appendfilename']}.1.incr.aof"
            manifest = path / f"{server['appendfilename']}.manifest"

            aof.touch()
            manifest.write_text(f"file {aof.name} seq 1 type i\n")

    if server["dir"] and server["dbfilename"]:
        path = Path(server["dir"]) / server["dbfilename"]
        if path.exists():
            with open(path, "rb") as f:
                load_rdb(f.read())
        else:
            print(f"No RDB file found at {path}, starting with empty store")
