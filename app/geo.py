"""Geospatial commands: 52-bit interleaved geohash scores on top of sorted sets."""

import math

from app.resp import array, bulk, integer
from app.state import global_store

MIN_LATITUDE = -85.05112878


MAX_LATITUDE = 85.05112878


MIN_LONGITUDE = -180


MAX_LONGITUDE = 180


LATITUDE_RANGE = MAX_LATITUDE - MIN_LATITUDE


LONGITUDE_RANGE = MAX_LONGITUDE - MIN_LONGITUDE


def geoadd_encode(latitude: float, longitude: float) -> int:
    # Normalize to the range 0-2^26
    normalized_latitude = 2**26 * (latitude - MIN_LATITUDE) / LATITUDE_RANGE
    normalized_longitude = 2**26 * (longitude - MIN_LONGITUDE) / LONGITUDE_RANGE

    # Truncate to integers
    normalized_latitude = int(normalized_latitude)
    normalized_longitude = int(normalized_longitude)

    return interleave(normalized_latitude, normalized_longitude)


def interleave(x: int, y: int) -> int:
    x = spread_int32_to_int64(x)
    y = spread_int32_to_int64(y)

    y_shifted = y << 1
    return x | y_shifted


def spread_int32_to_int64(v: int) -> int:
    v = v & 0xFFFFFFFF

    v = (v | (v << 16)) & 0x0000FFFF0000FFFF
    v = (v | (v << 8)) & 0x00FF00FF00FF00FF
    v = (v | (v << 4)) & 0x0F0F0F0F0F0F0F0F
    v = (v | (v << 2)) & 0x3333333333333333
    v = (v | (v << 1)) & 0x5555555555555555

    return v


def geoadd_decode(geo_code: int) -> (float, float):
    # Align bits of both latitude and longitude to take even-numbered position
    y = geo_code >> 1
    x = geo_code
    
    # Compact bits back to 32-bit ints
    grid_latitude_number = compact_int64_to_int32(x)
    grid_longitude_number = compact_int64_to_int32(y)
    
    return convert_grid_numbers_to_coordinates(grid_latitude_number, grid_longitude_number)


def compact_int64_to_int32(v: int) -> int:
    """
    Compact a 64-bit integer with interleaved bits back to a 32-bit integer.
    This is the reverse operation of spread_int32_to_int64.
    """
    v = v & 0x5555555555555555
    v = (v | (v >> 1)) & 0x3333333333333333
    v = (v | (v >> 2)) & 0x0F0F0F0F0F0F0F0F
    v = (v | (v >> 4)) & 0x00FF00FF00FF00FF
    v = (v | (v >> 8)) & 0x0000FFFF0000FFFF
    v = (v | (v >> 16)) & 0x00000000FFFFFFFF
    return v


def convert_grid_numbers_to_coordinates(grid_latitude_number, grid_longitude_number) -> (float, float):
    # Calculate the grid boundaries
    grid_latitude_min = MIN_LATITUDE + LATITUDE_RANGE * (grid_latitude_number / (2**26))
    grid_latitude_max = MIN_LATITUDE + LATITUDE_RANGE * ((grid_latitude_number + 1) / (2**26))
    grid_longitude_min = MIN_LONGITUDE + LONGITUDE_RANGE * (grid_longitude_number / (2**26))
    grid_longitude_max = MIN_LONGITUDE + LONGITUDE_RANGE * ((grid_longitude_number + 1) / (2**26))
    
    # Calculate the center point of the grid cell
    latitude = (grid_latitude_min + grid_latitude_max) / 2
    longitude = (grid_longitude_min + grid_longitude_max) / 2
    return (latitude, longitude)


def handle_geoadd(parts):
    key = parts[4]
    long, lat, member = float(parts[6]), float(parts[8]), parts[10]
    if not(MIN_LONGITUDE <= long <= MAX_LONGITUDE and MIN_LATITUDE <= lat <= MAX_LATITUDE):
        return f"-ERR invalid longitude,latitude pair #{long},{lat}\r\n".encode()
    global_store.setdefault(key, [])
    score = geoadd_encode(lat, long)
    global_store[key].append((score, member))
    return integer(1)


def handle_geopos(parts):
    key = parts[4]
    members = parts[6::2]

    if key not in global_store:
        return array(len(members)) + b"".join(b"*-1\r\n" for _ in members)
    
    zset = global_store[key]
    member_to_score = {member: score for score, member in zset}

    response = [array(len(members))]
    for member in members:
        if member in member_to_score:
            lat, long = geoadd_decode(member_to_score[member])
            response.append(array(2))
            response.append(bulk(str(long)))
            response.append(bulk(str(lat)))
        else:
            response.append(b"*-1\r\n")

    return b"".join(response)


def haversine_distance(lat1, long1, lat2, long2):
    R = 6372797.560856  # Earth radius in meters

    lat1_rad = math.radians(lat1)
    long1_rad = math.radians(long1)
    lat2_rad = math.radians(lat2)
    long2_rad = math.radians(long2)

    dlat = lat2_rad - lat1_rad
    dlong = long2_rad - long1_rad

    a = math.sin(dlat / 2)**2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlong / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))

    distance = R * c
    return round(distance, 4)


def handle_geodist(parts):
    key = parts[4]
    member1 = parts[6]
    member2 = parts[8]
    
    if key not in global_store:
        return b"$-1\r\n"

    zset = global_store[key]
    member_to_score = {member: score for score, member in zset}

    if member1 not in member_to_score or member2 not in member_to_score:
        return b"$-1\r\n"

    score1 = member_to_score[member1]
    score2 = member_to_score[member2]

    lat1, long1 = geoadd_decode(score1)
    lat2, long2 = geoadd_decode(score2)

    distance = haversine_distance(lat1, long1, lat2, long2)

    return bulk(str(distance))


def handle_geosearch(parts):
    key, comand, long, lat, _, radius, unit = parts[4], parts[6], float(parts[8]), float(parts[10]), parts[12], float(parts[14]), parts[16].lower()

    results = []
    for score, member in global_store[key]:
        member_lat, member_long = geoadd_decode(score)
        distance = haversine_distance(lat, long, member_lat, member_long)
        print(f"Place: {member}, Distance: {distance} meters from {member}")
        if distance <= radius:
            results.append(member)

    return array(len(results)) + b"".join(bulk(member) for member in results)
