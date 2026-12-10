#!/usr/bin/env bash
# Start only our own null-renderer server, collect Town10 data, then remove it.
set -eu
OUT=${1:?fresh dataset output path required}
C=${CARLA_ROOT:-/mnt/hdd/hj_ws_results/carla_1_0}
E=${DETECTOR_ENV:-$HOME/.local/share/trc-pcdet-20261207}
PKG="$C/package/Carla-1.0-Linux-Shipping"
[[ ! -e "$OUT" && ! -e "$OUT.server.log" && -f "$E/loopback.so" ]]
for port in 2620 2621 2622 8620; do
    [[ -z "$(ss -Hltn "sport = :$port")" ]] || exit 1
done
export LD_PRELOAD="$E/loopback.so" OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
setsid "$PKG/CarlaUnreal/Binaries/Linux/CarlaUnreal-Linux-Shipping" CarlaUnreal \
    -nullrhi -nosound -carla-rpc-port=2620 -carla-streaming-port=2621 -carla-secondary-port=2622 \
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
for _ in {1..90}; do
    kill -0 "$pid" || exit 1
    [[ -z "$(ss -Hltn 'sport = :2620')" ]] || break
    sleep 1
done
ss -Hltn 'sport = :2620' | grep -qE '127\.0\.0\.1:2620|\[::1\]:2620'
case ${2:-collect} in
    g1) "$C/venv/bin/python3" -I -B "$(dirname "$0")/carla_g1_capture.py" "$OUT";;
    gate-record|gate-single|gate-batch)
        "$C/venv/bin/python3" -I -B "$(dirname "$0")/carla_replay_gate.py" "$OUT" --stage "${2#gate-}";;
    repeat) "$C/venv/bin/python3" -I -B "$(dirname "$0")/carla_detector_repeat.py" "$OUT";;
    fresh) "$C/venv/bin/python3" -I -B "$(dirname "$0")/carla_detector_repeat.py" "$OUT" --fresh-capture;;
    collect) "$C/venv/bin/python3" -I -B "$(dirname "$0")/carla_detector_collect.py" "$OUT" --execute;;
    *) exit 2;;
esac
