"""Lists, including blocking BLPOP."""

from app.resp import array, bulk, integer
from app.state import get_condition, global_store, increment_key_version

def handle_rpush(parts):
    key = parts[4]
    value = parts[6:len(parts):2]  # Get all values to be pushed
    cond = get_condition(key)
    with cond:
        if key not in global_store:
            global_store[key] = []   # Initialize as a list
        elif not isinstance(global_store[key], list):
            return b"-ERR wrong type\r\n"
        global_store[key].extend(value)
        increment_key_version(key)
        cond.notify()
    return integer(len(global_store[key]))


def handle_lrange(parts):
    key, left, right = parts[4], int(parts[6]), int(parts[8])
    if key not in global_store or not isinstance(global_store[key], list):
        return array(0)
    if right == -1:
        right = len(global_store[key]) - 1
    print(f"global_store[{key}]: {global_store[key]}")
    lst = global_store[key][left:right + 1]
    return array(len(lst)) + b"".join(bulk(item) for item in lst)


def handle_lpush(parts):
    key = parts[4]
    value = parts[6:len(parts):2]  # Get all values to be pushed
    cond = get_condition(key)
    with cond:
        if key not in global_store:
            global_store[key] = []  # Initialize as a list
        elif not isinstance(global_store[key], list):
            return b"-ERR wrong type\r\n"
        global_store[key][0:0] = value[::-1]  # Prepend in place
        increment_key_version(key)
        cond.notify()
    return integer(len(global_store[key]))


def handle_llen(parts):
    key = parts[4]
    if key not in global_store or not isinstance(global_store[key], list):
        return integer(0)
    return integer(len(global_store[key]))


def handle_lpop(parts):
    key = parts[4]
    count = int(parts[6]) if len(parts) > 6 else 1
    if key not in global_store or not isinstance(global_store[key], list) or len(global_store[key]) == 0:
        return b"$-1\r\n"
    popped_items = []

    for _ in range(min(count, len(global_store[key]))):
        popped_items.append(global_store[key].pop(0))
    print(f"Popped items from {key}: {popped_items}")
    response = [array(len(popped_items))]
    if count == 1:
        item = popped_items[0]
        return bulk(item)
    
    for item in popped_items:
        response.append(bulk(item))
    increment_key_version(key)
    return  b"".join(response)


def handle_blpop(parts):
    key = parts[4]
    timeout =  None if float(parts[6]) == 0 else float(parts[6])
    cond = get_condition(key)

    with cond:
        success = cond.wait_for(
            lambda: key in global_store and isinstance(global_store[key], list) and len(global_store[key]) > 0,
            timeout=timeout
        )
        print("success =", success,"timeout =", timeout)

        if not success:
            return b"*-1\r\n"

        item = global_store[key].pop(0)
        increment_key_version(key)
        return(
            array(2)
            + bulk(key)
            + bulk(item)
        )
