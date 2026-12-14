#!/usr/bin/env bash
# One dedicated loopback-only null-renderer CARLA server for one data shard; removed on exit.
# usage: carla_detector_session_k10.sh OUT_SHARD_DIR PORT --split train --junctions 664 841 --drives 14
set -eu
OUT=${1:?fresh shard output path required}
PORT=${2:?rpc port required}
shift 2
C=${CARLA_ROOT:-/mnt/hdd/hj_ws_results/carla_1_0}
E=${DETECTOR_ENV:-$HOME/.local/share/trc-pcdet-20261207}
PKG="$C/package/Carla-1.0-Linux-Shipping"
[[ ! -e "$OUT" && ! -e "$OUT.server.log" && -f "$E/loopback.so" ]]
for port in "$PORT" $((PORT+1)) $((PORT+2)) $((PORT+6000)); do
    [[ -z "$(ss -Hltn "sport = :$port")" ]] || exit 1
done
mkdir -p "$(dirname "$OUT")"
export LD_PRELOAD="$E/loopback.so" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
setsid "$PKG/CarlaUnreal/Binaries/Linux/CarlaUnreal-Linux-Shipping" CarlaUnreal \
    -nullrhi -nosound -carla-rpc-port="$PORT" -carla-streaming-port=$((PORT+1)) -carla-secondary-port=$((PORT+2)) \
    -userdir="$OUT.server_state" \
    >"$OUT.server.log" 2>&1 &
pid=$!
cleanup() {
    kill -TERM -- "-$pid" 2>/dev/null || true
    for _ in {1..20}; do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
    kill -KILL -- "-$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT TERM
for _ in {1..120}; do
    kill -0 "$pid" || exit 1
    [[ -z "$(ss -Hltn "sport = :$PORT")" ]] || break
    sleep 1
done
ss -Hltn "sport = :$PORT" | grep -qE "127\.0\.0\.1:$PORT|\[::1\]:$PORT"
"$C/venv/bin/python3" -I -B -u "$(dirname "$0")/carla_detector_collect_k10.py" "$OUT" --port "$PORT" "$@" --execute
