"""SETBIT, GETBIT, STRLEN, BITCOUNT and BITOP on Latin-1 strings."""

from app.resp import integer
from app.state import global_store, increment_key_version

def handle_setbit(parts):
    key = parts[4]
    offset = int(parts[6])
    bit_value = int(parts[8])

    val, _ = global_store.get(key, ("", None))

    val = bytearray(val.encode("latin-1"))
    byte_index = offset // 8
    bit_index = offset % 8

    while len(val) <= byte_index:
        val.append(0)

    current_bit = (val[byte_index] >> (7 - bit_index)) & 1

    if bit_value == 1:
        val[byte_index] |= (1 << (7 - bit_index))
    else:
        val[byte_index] &= ~(1 << (7 - bit_index))

    global_store[key] = (val.decode("latin-1"), None)
    increment_key_version(key)
    return integer(current_bit)


def handle_getbit(parts):
    key = parts[4]
    offset = int(parts[6])

    val, _ = global_store.get(key, ("", None))

    byte_index = offset // 8
    bit_index = offset % 8

    if byte_index >= len(val): return integer(0)

    byte = val.encode("latin-1")[byte_index]
    bit_value = (byte >> (7 - bit_index)) & 1

    return integer(bit_value)


def handle_strlen(parts):
    key = parts[4]
    val, _ = global_store.get(key, ("", None))
    return integer(len(val))


def handle_bitcount(parts):
    key = parts[4]
    left = int(parts[6]) if len(parts) > 6 else 0
    right = int(parts[8]) if len(parts) > 8 else -1
    val, _ = global_store.get(key, ("", None))
    val = val.encode("latin-1")
    val = val[left:right + 1] if right != -1 else val[left:]

    return integer(sum(bin(byte).count("1") for byte in val))


def handle_bitop(parts):
    command = parts[4].upper()
    dest_key = parts[6]
    source_keys = parts[8::2]
    result = bytearray()
    if command == "AND":
        values = []
        for key in source_keys:
            val, _ = global_store.get(key, ("", None))
            values.append(val.encode("latin-1"))
        max_len = max(len(val) for val in values)
        result = bytearray(max_len)
        for i in range(max_len):
            result[i] = 0xFF
            for val in values:
                if i < len(val):
                    result[i] &= val[i]
                else:
                    result[i] &= 0x00
        global_store[dest_key] = (result.decode("latin-1"), None)
    elif command == "OR":
        values = []
        for key in source_keys:
            val, _ = global_store.get(key, ("", None))
            values.append(val.encode("latin-1"))
        max_len = max(len(val) for val in values)
        result = bytearray(max_len)
        for i in range(max_len):
            result[i] = 0x00
            for val in values:
                if i < len(val):
                    result[i] |= val[i]
                else:
                    result[i] |= 0x00
        global_store[dest_key] = (result.decode("latin-1"), None)
    return integer(len(result))
