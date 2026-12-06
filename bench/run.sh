#!/bin/sh
# Benchmark this server against a real redis-server with redis-benchmark.
# Usage: bench/run.sh [requests] [clients]   (needs redis-server and redis-benchmark on PATH)
set -e
cd "$(dirname "$0")/.."
N=${1:-20000}
C=${2:-50}
TESTS=set,get,incr,lpush,rpush,lpop
PY=${PYTHON:-python3}
DIR=$(mktemp -d)

redis-server --port 6390 --save "" --appendonly no --dir "$DIR" >/dev/null &
REAL=$!
"$PY" -m app.main --port 6391 --dir "$DIR" >/dev/null 2>&1 &
OURS=$!
trap 'kill $REAL $OURS 2>/dev/null; wait 2>/dev/null; rm -rf "$DIR"' EXIT
sleep 1

echo "== real redis-server ($(redis-server --version | awk '{print $3}'))"
redis-benchmark -p 6390 -t "$TESTS" -n "$N" -c "$C" --csv
echo "== this server ($("$PY" --version))"
redis-benchmark -p 6391 -t "$TESTS" -n "$N" -c "$C" --csv
