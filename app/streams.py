"""Streams: XADD ID generation and validation, XRANGE and blocking XREAD."""

import time

from app.resp import array, bulk
from app.state import get_condition, global_store, increment_key_version

def validate_xadd_id(key, id):
    if len(global_store[key]) == 0:
        return True
    last_id = global_store[key][-1].get("id") 
    last_id_time, last_id_seq = map(int, last_id.split("-"))
    new_id_time, new_id_seq = map(int, id.split("-"))
    return (new_id_time > last_id_time) or (new_id_time == last_id_time and new_id_seq > last_id_seq)


def generate_xadd_id(key, id):
    if '*' not in id:
        return id

    last_id = global_store[key][-1].get("id") if global_store[key] else None
    if id == '*':
        print(f"Generating new ID for key '{key}' with '*'")
        id = f"{int(time.time() * 1000)}-0"  # Use current time in milliseconds
        if last_id:
            last_id_time, last_id_seq = map(int, last_id.split("-"))
            new_id_time, new_id_seq = map(int, id.split("-"))
            if new_id_time == last_id_time:
                id = f"{new_id_time}-{last_id_seq + 1}"
        return id
    else:
        pre, seq = id.split('-') 
        if last_id:
            last_id_time, last_id_seq = map(int, last_id.split("-"))
            if int(pre) > last_id_time:
                return f"{pre}-0"
            return f"{pre}-{last_id_seq + 1}"
        return f"{pre}-0" if pre != '0' else "0-1"


def handle_xadd(parts):
    key = parts[4]
    id = parts[6]
    field_value_pairs = parts[8:len(parts):2]  # Get all field-value pairs
    if id == "0-0":
        return f"-ERR The ID specified in XADD must be greater than {id}\r\n".encode()
    if key not in global_store:
        global_store[key] = []  # Initialize as a list for stream entries
    elif not isinstance(global_store[key], list):
        return b"-ERR wrong type\r\n"
    id = generate_xadd_id(key, id)
    if not validate_xadd_id(key, id):
        return b"-ERR The ID specified in XADD is equal or smaller than the target stream top item\r\n"
    entry = {"id": id}
    for i in range(0, len(field_value_pairs), 2):
        field = field_value_pairs[i]
        value = field_value_pairs[i + 1]
        entry[field] = value
    cond = get_condition(key)
    with cond:
        global_store[key].append(entry)
        increment_key_version(key)
        cond.notify()
    return f"${len(id)}\r\n{id}\r\n".encode()


def handle_xrange(parts):
    key = parts[4]
    start_id = parts[6]
    end_id = parts[8]
    
    if not (key in global_store and isinstance(global_store[key], list) and all(isinstance(entry, dict) and "id" in entry for entry in global_store[key])):
        return array(0)

    entries = []
    for entry in global_store[key]:
        entry_id = entry["id"]
        if (start_id == "-" or entry_id >= start_id) and (end_id == "+" or entry_id <= end_id):
            entries.append(entry)
        
    response = [array(len(entries))]
    for entry in entries:
        response.append(array(2))
        response.append(bulk(entry['id']))

        flat = []
        for k, v in entry.items():
            if k != "id":
                flat.extend([k, v])

        response.append(array(len(flat)))
        for item in flat:
            response.append(bulk(item))

    return b"".join(response)


def handle_xread(parts):
    streams_index = parts.index("streams")
    args = parts[streams_index + 2::2]  # Skip "$len" elements
    n = len(args) // 2
    keys = args[:n]
    ids = args[n:]
    dollar_id = None
    if parts[4].upper() == "BLOCK":
        block_time = int(parts[6])
        timeout = block_time / 1000.0 if block_time > 0 else None
        key = keys[0]  # Assuming only one key for simplicity
        last_id = ids[0]  # Corresponding ID for the key
        if  last_id == '$':
            last_id = global_store[key][-1]["id"] if key in global_store and global_store[key] else "0-0"
            dollar_id = last_id
        cond = get_condition(key)
        print(f"Waiting for new entries in stream '{key}' after ID '{last_id}' with timeout {timeout} seconds")
        with cond:
            success = cond.wait_for(
                lambda: (
                    key in global_store
                    and any(entry["id"] > last_id for entry in global_store[key])
                ),
                timeout=timeout,
            )
            print(global_store[key])
            print("success =", success,"timeout =", timeout)
    
            if not success:
                return b"*-1\r\n"
            

    response = [array(len(keys))]
    for key, last_id in zip(keys, ids):
        if last_id == '$' and dollar_id is not None:
            last_id = dollar_id
        print(f"Fetching entries from stream '{key}' after ID '{last_id}'")
        if not (key in global_store and isinstance(global_store[key], list) and all(isinstance(entry, dict) and "id" in entry for entry in global_store[key])):
                return array(0)
        entries = []
        print(f"global_store[{key}]: {global_store[key]}")
        for entry in global_store[key]:
            entry_id = entry["id"]
            if (entry_id > last_id):
                entries.append(entry)
        
        response.append(array(2))                  # [stream name, entries]
        response.append(bulk(key))
        response.append(array(len(entries)))
        for entry in entries:
            response.append(array(2))
            response.append(bulk(entry['id']))

            flat = []
            for k, v in entry.items():
                if k != "id":
                    flat.extend([k, v])

            response.append(array(len(flat)))

            for item in flat:
                response.append(bulk(item))
    return b"".join(response)
