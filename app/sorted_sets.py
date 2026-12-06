"""Sorted sets, stored as sorted lists of (score, member)."""

import bisect

from app.resp import array, bulk, integer
from app.state import global_store, increment_key_version

def handle_zadd(parts):
    key = parts[4]

    if key not in global_store:
        global_store[key] = []
    elif not isinstance(global_store[key], list):
        return b"-ERR wrong type\r\n"

    zset = global_store[key]
    added = 0

    for i in range(6, len(parts) - 1, 4):
        score = float(parts[i])

        if score.is_integer():
            score = int(score)

        member = parts[i + 2]

        for j, (old_score, old_member) in enumerate(zset):
            if old_member == member:
                zset.pop(j)
                break
        else:
            added += 1

    bisect.insort(zset, (score, member))

    increment_key_version(key)

    return integer(added)


def handle_zscore(parts):
    key = parts[4]
    member = parts[6]

    if key not in global_store or not isinstance(global_store[key], list):
        return b"$-1\r\n"

    zset = global_store[key]

    for score, m in zset:
        if m == member:
            return bulk(str(score))

    return b"$-1\r\n"


def handle_zrem(parts):
    key = parts[4]
    member = parts[6]

    if key not in global_store or not isinstance(global_store[key], list):
        return integer(0)

    zset = global_store[key]
    for j, (score, old_member) in enumerate(zset):
        if old_member == member:
            zset.pop(j)
            increment_key_version(key)
            return integer(1)

    return integer(0)


def handle_zrank(parts):
    key = parts[4]
    member = parts[6]

    if key not in global_store or not isinstance(global_store[key], list):
        return b"$-1\r\n"

    zset = global_store[key]

    for rank, (score, m) in enumerate(zset):
        if m == member:
            return integer(rank)

    return b"$-1\r\n"


def handle_zcard(parts):
    key = parts[4]

    if key not in global_store or not isinstance(global_store[key], list):
        return integer(0)

    zset = global_store[key]
    return integer(len(zset))


def handle_zrange(parts):
    key = parts[4]
    start = int(parts[6])
    end = int(parts[8])

    if key not in global_store or not isinstance(global_store[key], list):
        return array(0)
    if end == -1:
        end = len(global_store[key]) - 1
    zset = global_store[key]
    selected_members = zset[start:end + 1]

    response = [array(len(selected_members))]
    for item in selected_members:
        member = item[-1]
        response.append(bulk(member))


    return b"".join(response)
