#!/usr/bin/env bash
# Remote bench host: build on this machine, load and test the carrier through a Linux PC that has the carrier's USB
# (FT2232H: JTAG on channel A, UARTbone on channel B) and a wired Ethernet link to the board (gw/README.md, "Remote bench").
#
#   gw/bench.sh setup               once: venv on the bench host (host/ + sim/ requirements, LiteX as pinned in gw/requirements.txt)
#   gw/bench.sh sync                copy host/, sim/ and the variant's bitstream + csr.csv to the bench host
#   gw/bench.sh load                sync, then load the bitstream into SRAM over JTAG (volatile; power cycle = flash image)
#   gw/bench.sh rh ARGS...          radarhost on the bench host, e.g.  rh --ip 192.168.1.50 info   /  rh uart link
#                                   ("uart" in place of the connection options = --port <the FT2232H's UART>)
#   gw/bench.sh fetch FILE [DEST]   copy a file (e.g. a recording) from the bench directory back here
#   gw/bench.sh sh [CMD...]         shell (or one command) in the bench directory, with a tty
#
# Environment (machine-specific, never edit the script): BENCH_HOST (ssh host, default balha; put User/ControlMaster in
# ~/.ssh/config), BENCH_DIR (remote directory, default zradar-bench), BENCH_VARIANT (gw/build/<variant>, default carrier),
# BENCH_OCS (remote OSS CAD Suite, default ~/opt/oss-cad-suite), BENCH_UART (default: the FT2232H channel B by-id path).
# The bench host needs: Python 3 with venv, the OSS CAD Suite unpacked in $BENCH_OCS, the user in plugdev (JTAG) and dialout
# (UART), and inbound UDP from the board allowed (stream port 5000).
set -euo pipefail

HOST=${BENCH_HOST:-balha}
DIR=${BENCH_DIR:-zradar-bench}
VARIANT=${BENCH_VARIANT:-carrier}
OCS=${BENCH_OCS:-'~/opt/oss-cad-suite'}
UART=${BENCH_UART:-/dev/serial/by-id/usb-FTDI_Dual_RS232-HS-if01-port0}
ROOT=$(cd "$(dirname "$0")/.." && pwd)

remote() { ssh "$HOST" "cd $DIR && $*"; }
quote() { local out="" a; for a in "$@"; do out+=" $(printf '%q' "$a")"; done; printf '%s' "$out"; }

sync() {
    local build="gw/build/$VARIANT"
    [[ -f "$ROOT/$build/gateware/radar_gw.bit" ]] || { echo "no bitstream in $build (gw/build.py --build)" >&2; exit 1; }
    ssh "$HOST" "mkdir -p $DIR/$build/gateware"
    rsync -a --delete --exclude __pycache__ --exclude .pytest_cache "$ROOT/host" "$ROOT/sim" "$HOST:$DIR/"
    rsync -a "$ROOT/gw/requirements.txt" "$HOST:$DIR/gw/"
    rsync -a "$ROOT/$build/csr.csv" "$HOST:$DIR/$build/"
    rsync -a "$ROOT/$build/gateware/radar_gw.bit" "$HOST:$DIR/$build/gateware/"
    echo "synced $build ($(git -C "$ROOT" describe --always --dirty)) to $HOST:$DIR"
}

cmd=${1:-}; shift || true
case "$cmd" in
    setup)
        ssh "$HOST" "mkdir -p $DIR"; sync
        remote "python3 -m venv .venv && .venv/bin/pip -q install -U pip && .venv/bin/pip -q install -r host/requirements.txt -r sim/requirements.txt \
                && .venv/bin/pip -q install \"\$(grep -i '^litex @' gw/requirements.txt)\" && $OCS/bin/openFPGALoader --Version" ;;
    sync)  sync ;;
    load)  sync; remote "$OCS/bin/openFPGALoader -c ft2232 gw/build/$VARIANT/gateware/radar_gw.bit" ;;
    rh)
        [[ "${1:-}" == uart ]] && { shift; set -- --port "$UART" "$@"; }
        ssh -t "$HOST" "cd $DIR && PYTHONPATH=host .venv/bin/python -m radarhost$(quote "$@")" ;;
    fetch) scp "$HOST:$DIR/$1" "${2:-.}" ;;
    sh)    if (($#)); then ssh -t "$HOST" "cd $DIR && $(quote "$@")"; else ssh -t "$HOST" "cd $DIR && exec \$SHELL -l"; fi ;;
    *)     sed -n '2,20p' "$0"; exit 1 ;;
esac
