#!/bin/sh
# Run KiCad ERC + netlist export + PDF for every project (macOS, Linux, or Windows KiCad from WSL). Output in hw/_out/<project>/
HW="$(cd "$(dirname "$0")/.." && pwd)"
K="$(python3 -I "$HW/tools/kicad_env.py" cli)" || exit 1
case "$K" in
  *.exe) P() { wslpath -w "$1"; }; SEP='\\' ;;       # Windows binary: Windows paths
  *)     P() { echo "$1"; };       SEP='/'  ;;
esac
for p in ${@:-radar_lo radar_rf radar_carrier radar_minicarrier}; do
  mkdir -p "$HW/_out/$p"
  W=$(P "$HW/$p"); O=$(P "$HW/_out/$p")
  echo "== $p"
  "$K" sch erc --severity-all --format json -o "$O${SEP}erc.json" "$W${SEP}$p.kicad_sch" 2>&1 | grep -v "^$"
  "$K" sch export netlist --format kicadxml -o "$O${SEP}$p.xml" "$W${SEP}$p.kicad_sch" 2>&1 | tail -1
  "$K" sch export pdf -o "$O${SEP}$p.pdf" "$W${SEP}$p.kicad_sch" 2>&1 | tail -1
done
