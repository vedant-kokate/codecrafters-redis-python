[![progress-banner](https://backend.codecrafters.io/progress/redis/5524b540-1740-470e-a270-03e30a7b6e93)](https://app.codecrafters.io/users/vedant-kokate?r=2qF)

# Redis server in Python

A Redis-compatible server written from scratch in Python, using only the standard library (`socket`, `threading`, `bisect`). `redis-cli` can talk to it. It supports strings, lists, streams, sorted sets, geospatial commands, bitmaps, transactions with `WATCH`, pub/sub, users and passwords, RDB and AOF persistence, and primary/replica replication with `WAIT`.

It was built for the CodeCrafters [Build Your Own Redis](https://codecrafters.io/challenges/redis) challenge, and it passes every stage. I wanted to understand Redis as a system rather than only use it as a dependency.

```console
$ ./your_program.sh --port 6379 &
$ redis-cli GEOADD places 2.2944692 48.8584625 eiffel
(integer) 1
$ redis-cli GEOADD places -0.0884948 51.506479 london
(integer) 1
$ redis-cli GEODIST places eiffel london
"339887.1768"
```

## Commands

| Area | Commands |
| --- | --- |
| Basics | `PING`, `ECHO`, `INFO`, `CONFIG GET`, `KEYS`, `TYPE` |
| Strings | `SET` (with `PX`), `GET`, `INCR`, `STRLEN` |
| Lists | `LPUSH`, `RPUSH`, `LPOP`, `BLPOP`, `LLEN`, `LRANGE` |
| Streams | `XADD` (with `*` and `<ms>-*` IDs), `XRANGE`, `XREAD` (with `BLOCK` and `$`) |
| Sorted sets | `ZADD`, `ZRANK`, `ZRANGE`, `ZCARD`, `ZSCORE`, `ZREM` |
| Geospatial | `GEOADD`, `GEOPOS`, `GEODIST`, `GEOSEARCH ... FROMLONLAT ... BYRADIUS` |
| Bitmaps | `SETBIT`, `GETBIT`, `BITCOUNT`, `BITOP AND/OR` |
| Transactions | `MULTI`, `EXEC`, `DISCARD`, `WATCH`, `UNWATCH` |
| Pub/Sub | `SUBSCRIBE`, `UNSUBSCRIBE`, `PUBLISH` |
| Auth | `AUTH`, `ACL WHOAMI`, `ACL GETUSER`, `ACL SETUSER` |
| Replication | `REPLCONF`, `PSYNC`, `WAIT` |

## How it's put together

Each client connection gets its own thread. A connection reads up to 1024 bytes, parses the RESP array, and looks up the command name in `COMMAND_HANDLERS`, a table that maps each name to its handler function. Everything is stored in one Python dict, `global_store`.

The code in `app/` is split by area:

| Module | What's in it |
| --- | --- |
| `main.py` | Command-line flags, the server socket and the accept loop |
| `dispatch.py` | The command table, parsing and per-connection handling |
| `state.py` | The keyspace, users, replicas, subscriptions and their locks |
| `resp.py` | RESP encoding, and splitting a stream into separate commands |
| `basics.py`, `bitmaps.py`, `lists.py`, `streams.py`, `sorted_sets.py`, `geo.py` | One module per data type |
| `transactions.py`, `pubsub.py`, `auth.py` | `MULTI`/`WATCH`, pub/sub, and users and passwords |
| `replication.py`, `persistence.py` | Both sides of replication, plus RDB, AOF and `CONFIG GET` |

**Data types.**
- Strings are stored as `(value, expiry)` pairs, and a key expires when it's read: `GET` deletes it if the time has passed.
- Lists are Python lists.
- A stream is a list of dicts, and each dict has an `id` field.
- A sorted set is a list of `(score, member)` pairs, kept in order with `bisect.insort`, so `ZRANK` is just the position in the list.

**Geo is built on sorted sets.** It works the same way as in real Redis. `GEOADD` maps the latitude and longitude onto a 26-bit grid each, interleaves the bits of the two numbers into one 52-bit integer, and stores that integer as the member's score. `GEOPOS` reverses this and returns the centre of the grid cell. `GEODIST` uses the haversine formula with the Earth radius Redis uses (6372797.560856 m), so its distances match real Redis.

**Blocking commands.** Each key has its own `threading.Condition`. `BLPOP` and `XREAD BLOCK` wait on it with `wait_for(predicate, timeout)`. `RPUSH`, `LPUSH` and `XADD` notify it.

**Transactions and `WATCH`.** Every write increases a version number for the key it changed. `WATCH` remembers the current version of each watched key. If any of those versions has changed when `EXEC` runs, `EXEC` returns a null array and runs nothing. Queued commands are kept as parsed parts. `EXEC` turns them back into RESP and runs them through the normal parser.

**Pub/Sub.** Once a connection subscribes to a channel, it can only run `(UN)SUBSCRIBE`, `PING` and `QUIT`, as in real Redis. In that state, `PING` replies with `["pong", ""]` instead of `+PONG`.

**Users and passwords.** The `default` user starts with no password. After `ACL SETUSER default >secret`, the server stores the password's SHA-256 hash and removes `nopass`. From then on, new connections get `-NOAUTH` until they run `AUTH`.

**Bitmaps.** Strings are stored as Latin-1, so each character is exactly one byte. That lets `SETBIT` and `BITOP` use Python strings as byte arrays.

## Replication

Start a replica with `--replicaof "<host> <port>"`. It runs the same handshake as Redis: `PING`, `REPLCONF listening-port`, `REPLCONF capa psync2`, `PSYNC ? -1`. Then it reads the `FULLRESYNC` line and the RDB file, using the RDB's length prefix to know how many bytes to read.

One detail matters here. The primary often sends the first commands in the same TCP packet as the end of the RDB file. The replica keeps whatever bytes came after the RDB and processes them before reading anything else. Without that, it would silently lose those commands.

After the handshake:
- **Commands from the primary.** One read can hold several commands, so `split_commands` uses the RESP length prefixes to separate them.
- **Offset.** The replica counts every byte it processes. It answers only `REPLCONF GETACK`, with that byte count.
- **On the primary.** `SET` is forwarded to every replica, and the primary keeps its own byte count. `WAIT n timeout` sends `GETACK *` to all replicas. It then waits on a condition until `n` of them have reported an offset at least that high, or the timeout runs out.

## Persistence

- **RDB.** With `--dir` and `--dbfilename`, string keys and their expiry times (in seconds or milliseconds) are loaded from an RDB file at startup.
- **AOF.** With `--appendonly yes`, the server creates `appendonlydir/` with a manifest and a `.1.incr.aof` file. It appends write commands (`SET`, `RPUSH`, `LPUSH`, `LPOP`, `BLPOP`, `XADD`, `INCR`) to that file in RESP format. With `--appendfsync always`, it flushes the file to disk after every write. At startup, the AOF is replayed through the same parser that handles clients.

## Limitations

- Client commands are parsed by splitting on `\r\n` and reading arguments at fixed positions. The server assumes each read from a client holds exactly one whole command, so pipelining from clients isn't supported. (The replication stream does handle several commands per read, as described above.)
- Only `SET` is propagated to replicas.
- `ZADD` takes one score/member pair per call. `ZRANGE` supports `-1` as the end index, but no other negative indexes.
- `TYPE` returns `list` for sorted-set and geo keys, because they're stored as lists.
- `GEOSEARCH` treats the radius as metres, whatever unit is given.
- `KEYS` matches by substring, not glob patterns, and only `*` is handled as a special case.
- There is no eviction, no RDB saving, and no AOF rewriting.

## Tests

```sh
python -m pytest tests
```

There are 23 end-to-end tests. Each one starts the server as a real process and talks RESP to it over TCP, so the tests don't depend on how the code is organised. They cover:
- every command family
- `BLPOP` and `XREAD BLOCK` waking up
- `WATCH` aborting a transaction
- pub/sub and `AUTH`
- a primary and a replica with `WAIT`
- the AOF surviving a restart
- loading an RDB file written by a real `redis-server` (this test is skipped if `redis-server` isn't installed)

## Benchmark

[`bench/run.sh`](bench/run.sh) runs `redis-benchmark` (50 clients, 20,000 requests per command) against a real `redis-server` and against this server, one after the other on the same machine. These are the results on an Apple M2, running this server on Python 3.12:

| Command | Real Redis 8.10 (req/s) | This server (req/s) | Speed vs Redis | p50 latency, this server |
| --- | ---: | ---: | ---: | ---: |
| `SET` | 165,289 | 55,866 | 34% | 0.66 ms |
| `GET` | 196,078 | 57,971 | 30% | 0.60 ms |
| `INCR` | 200,000 | 57,971 | 29% | 0.60 ms |
| `LPUSH` | 185,185 | 49,383 | 27% | 0.65 ms |
| `RPUSH` | 198,020 | 57,307 | 29% | 0.59 ms |
| `LPOP` | 198,020 | 44,643 | 23% | 0.89 ms |

The server reaches about 30% of Redis's throughput, using one thread per connection and a dict. The gap shows up most in the slowest requests. The p99 latency is around 3.5 ms here, against 0.25 ms for Redis, because Python's global interpreter lock (GIL) lets only one of the 50 threads run at a time.

The benchmark also found two bugs, both now fixed:
- **`CONFIG GET save`.** redis-benchmark sends this first. The server crashed that connection's thread, and the client hung waiting for a reply.
- **`LPUSH`.** It rebuilt and printed the whole list on every call, which made it run at 2,328 req/s.

## Running it

Requires [uv](https://docs.astral.sh/uv/) and Python 3.14 or newer.

```sh
./your_program.sh --port 6379
./your_program.sh --port 6380 --replicaof "localhost 6379"
./your_program.sh --dir /tmp/redis --dbfilename dump.rdb --appendonly yes
```
