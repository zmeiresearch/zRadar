#!/usr/bin/env bash
# KiCad 3D renders for blog posts: angled (iso) and top views of the three boards, composed onto
# white / light-grey / dark backgrounds with a drop shadow, plus the bench views (carrier with
# RF1 in J1, RF2 in J2, LO in J3, to scale, assembled and exploded).
#
# Usage: tools/blog_renders/render.sh [OUT_DIR]          (default /tmp/radar_renders)
# Needs:  KiCad 10 (found by hw/tools/kicad_env.py; one render takes 40-90 s, run serially:
#         two kicad-cli renders in parallel lost a file once) and Python with Pillow:
#         PYTHON=/path/to/python-with-pillow (default python3), e.g.
#         python3 -m venv /tmp/imgvenv && /tmp/imgvenv/bin/pip install pillow
# Output: OUT_DIR/*_clear.png (raw renders), OUT_DIR/final/<view>__<background>.png
# Used for the zmeiresearch.com blog post of 2026-12-03 (bench_assembled, carrier_iso, lo_iso, light grey).
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
repo="$(cd "$here/../.." && pwd)"
out="${1:-/tmp/radar_renders}"
py="${PYTHON:-python3}"
mkdir -p "$out"
cli="$(python3 -I "$repo/hw/tools/kicad_env.py" cli)"
winpath() { if command -v wslpath >/dev/null && [[ "$cli" == *.exe ]]; then wslpath -w "$1"; else echo "$1"; fi; }

render() {   # name board [kicad-cli render options...]
    local name=$1 board=$2; shift 2
    echo "render $name"
    "$cli" pcb render --quality high --background transparent "$@" \
        -o "$(winpath "$out")/$name.png" "$(winpath "$repo/hw/radar_$board/radar_$board.kicad_pcb")" >/dev/null 2>&1
    [[ -s "$out/$name.png" ]] || { echo "render $name failed" >&2; exit 1; }
}
# zoom chosen so nothing is clipped (the composer crops to the board anyway)
render carrier_iso_clear carrier -w 2400 -h 1500 --perspective --rotate '-45,0,30' --zoom 1.1
render rf_iso_clear      rf      -w 2400 -h 1500 --perspective --rotate '-45,0,30' --zoom 0.8
render lo_iso_clear      lo      -w 2400 -h 1500 --perspective --rotate '-45,0,30' --zoom 0.8
render carrier_top_clear carrier -w 3000 -h 1500
render rf_top_clear      rf      -w 2400 -h 1500
render lo_top_clear      lo      -w 2400 -h 1500 --zoom 1.2

"$py" -I "$here/compose.py" "$out"   # every *_clear.png -> final/<view>__{white,lightgrey,dark,transparent}.png
"$py" -I "$here/bench.py" "$out"     # top views -> final/bench_{assembled,exploded}__*.png
echo "done: $out/final"
