import threading
import time

from conftest import Error


def test_ping_echo(r):
    assert r("PING") == "PONG"
    assert r("ECHO", "hey") == "hey"


def test_set_get(r):
    assert r("SET", "k", "v") == "OK"
    assert r("GET", "k") == "v"
    assert r("GET", "missing") is None


def test_set_px_expires(r):
    r("SET", "k", "v", "PX", "100")
    assert r("GET", "k") == "v"
    time.sleep(0.2)
    assert r("GET", "k") is None


def test_incr(r):
    assert r("INCR", "n") == 1
    assert r("INCR", "n") == 2
    r("SET", "s", "abc")
    assert isinstance(r("INCR", "s"), Error)


def test_type_and_keys(r):
    r("SET", "s", "1")
    r("RPUSH", "l", "a")
    r("XADD", "x", "1-1", "f", "v")
    assert r("TYPE", "s") == "string"
    assert r("TYPE", "l") == "list"
    assert r("TYPE", "x") == "stream"
    assert r("TYPE", "nope") == "none"
    assert sorted(r("KEYS", "*")) == ["l", "s", "x"]


def test_lists(r):
    assert r("RPUSH", "l", "a", "b") == 2
    assert r("LPUSH", "l", "y", "x") == 4
    assert r("LRANGE", "l", "0", "-1") == ["x", "y", "a", "b"]
    assert r("LLEN", "l") == 4
    assert r("LPOP", "l") == "x"
    assert r("LPOP", "l", "2") == ["y", "a"]


def test_blpop_wakes_on_rpush(server):
    waiter, pusher = server.client(), server.client()
    result = {}
    t = threading.Thread(target=lambda: result.update(v=waiter("BLPOP", "q", "0")))
    t.start()
    time.sleep(0.2)
    pusher("RPUSH", "q", "job")
    t.join(5)
    assert result["v"] == ["q", "job"]


def test_blpop_wakes_on_lpush(server):
    waiter, pusher = server.client(), server.client()
    result = {}
    t = threading.Thread(target=lambda: result.update(v=waiter("BLPOP", "q", "0")))
    t.start()
    time.sleep(0.2)
    pusher("LPUSH", "q", "job")
    t.join(5)
    assert result["v"] == ["q", "job"]


def test_blpop_times_out(r):
    start = time.time()
    assert r("BLPOP", "empty", "0.2") is None
    assert time.time() - start >= 0.2


def test_streams(r):
    assert r("XADD", "s", "1-1", "a", "1") == "1-1"
    assert r("XADD", "s", "1-*", "b", "2") == "1-2"
    assert isinstance(r("XADD", "s", "1-1", "c", "3"), Error)
    assert isinstance(r("XADD", "s", "0-0", "c", "3"), Error)
    assert r("XRANGE", "s", "-", "+") == [["1-1", ["a", "1"]], ["1-2", ["b", "2"]]]
    assert r("XREAD", "streams", "s", "1-1") == [["s", [["1-2", ["b", "2"]]]]]


def test_xread_block_wakes_on_xadd(server):
    reader, writer = server.client(), server.client()
    writer("XADD", "s", "1-1", "a", "1")
    result = {}
    t = threading.Thread(
        target=lambda: result.update(v=reader("XREAD", "block", "2000", "streams", "s", "$"))
    )
    t.start()
    time.sleep(0.2)
    writer("XADD", "s", "2-1", "b", "2")
    t.join(5)
    assert result["v"] == [["s", [["2-1", ["b", "2"]]]]]


def test_multi_exec(r):
    assert r("MULTI") == "OK"
    assert r("SET", "a", "1") == "QUEUED"
    assert r("INCR", "a") == "QUEUED"
    assert r("EXEC") == ["OK", 2]
    assert isinstance(r("EXEC"), Error)


def test_discard(r):
    r("MULTI")
    r("SET", "a", "1")
    assert r("DISCARD") == "OK"
    assert r("GET", "a") is None


def test_watch_aborts_when_key_changes(server):
    a, b = server.client(), server.client()
    assert a("WATCH", "k") == "OK"
    b("SET", "k", "changed")
    a("MULTI")
    a("SET", "k", "mine")
    assert a("EXEC") is None
    assert a("GET", "k") == "changed"


def test_pubsub(server):
    sub, pub = server.client(), server.client()
    assert sub("SUBSCRIBE", "news") == ["subscribe", "news", 1]
    assert sub("PING") == ["pong", ""]
    assert isinstance(sub("GET", "x"), Error)
    assert pub("PUBLISH", "news", "hello") == 1
    assert sub.read() == ["message", "news", "hello"]


def test_sorted_sets(r):
    assert r("ZADD", "z", "2", "b") == 1
    assert r("ZADD", "z", "1", "a") == 1
    assert r("ZADD", "z", "1.5", "b") == 0
    assert r("ZRANGE", "z", "0", "-1") == ["a", "b"]
    assert r("ZRANK", "z", "b") == 1
    assert r("ZSCORE", "z", "b") == "1.5"
    assert r("ZCARD", "z") == 2
    assert r("ZREM", "z", "a") == 1
    assert r("ZCARD", "z") == 1


def test_geo(r):
    assert r("GEOADD", "p", "2.2944692", "48.8584625", "eiffel") == 1
    assert r("GEOADD", "p", "-0.0884948", "51.506479", "london") == 1
    assert abs(float(r("GEODIST", "p", "eiffel", "london")) - 339887.18) < 1
    lon, lat = map(float, r("GEOPOS", "p", "eiffel")[0])
    assert abs(lon - 2.2944692) < 1e-4 and abs(lat - 48.8584625) < 1e-4
    assert r("GEOSEARCH", "p", "FROMLONLAT", "2.29", "48.85", "BYRADIUS", "5000", "m") == ["eiffel"]
    assert isinstance(r("GEOADD", "p", "200", "100", "bad"), Error)


def test_bitmaps(r):
    assert r("SETBIT", "b", "7", "1") == 0
    assert r("SETBIT", "b", "7", "1") == 1
    assert r("GETBIT", "b", "7") == 1
    assert r("GETBIT", "b", "100") == 0
    assert r("BITCOUNT", "b") == 1
    r("SETBIT", "c", "0", "1")
    assert r("BITOP", "OR", "d", "b", "c") == 1
    assert r("BITCOUNT", "d") == 2
    assert r("STRLEN", "d") == 1


def test_acl_and_auth(server):
    admin = server.client()
    assert admin("ACL", "WHOAMI") == "default"
    assert admin("ACL", "SETUSER", "default", ">secret") == "OK"
    newcomer = server.client()
    assert newcomer("GET", "x").startswith("NOAUTH")
    assert newcomer("AUTH", "default", "wrong").startswith("WRONGPASS")
    assert newcomer("AUTH", "default", "secret") == "OK"
    assert newcomer("PING") == "PONG"
