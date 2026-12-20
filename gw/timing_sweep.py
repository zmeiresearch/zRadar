"""Timing margin study: rerun nextpnr on an existing synthesised build over option sets x seeds (no bitstream written).

    .venv/bin/python -I gw/timing_sweep.py <build dir> [--seeds 1-5] [--opts "" "--router router2" "--placer sa"] [--jobs 4]

<build dir> is a build.py output directory (its gateware/radar_gw.json and .lpf are reused). Prints, per option set, the
achieved frequency of every clock per seed and the worst margin. FPGA tools from $OSS_CAD_SUITE (default ~/opt/oss-cad-suite).
"""
import argparse
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PNR_BASE = "--45k --package CABGA381 --speed 6 --timing-allow-fail"
LINE = re.compile(r"Max frequency for clock\s+'([^']+)':\s+([\d.]+) MHz \((PASS|FAIL) at ([\d.]+) MHz\)")
def short(clk):
    """Readable clock name: '$glbnet$eth_clocks0_rx$TRELLIS_IO_IN' -> 'eth_clocks0_rx'."""
    return clk.replace("$glbnet$", "").replace("$TRELLIS_IO_IN", "").replace("crg_", "")


def run(gw_dir, opts, seed, tag):
    log = gw_dir / f"sweep_{tag}_s{seed}.log"
    nextpnr = Path(os.environ.get("OSS_CAD_SUITE", Path.home() / "opt" / "oss-cad-suite")) / "bin" / "nextpnr-ecp5"
    cmd = f'{nextpnr} --json radar_gw.json --lpf radar_gw.lpf {PNR_BASE} --seed {seed} {opts} --log {log.name}'
    subprocess.run(cmd, shell=True, cwd=gw_dir, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    final = {}
    for line in log.read_text(errors="replace").splitlines() if log.exists() else []:
        m = LINE.search(line)
        if m:
            final[short(m[1])] = (float(m[2]), float(m[4]))
    return final


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("build_dir")
    ap.add_argument("--seeds", default="1-5")
    # defaults only: router2 and the SA placer were clearly worse on this design, and SA + router2 did not converge (2026-12-06)
    ap.add_argument("--opts", nargs="+", default=[""])
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args(argv)
    gw_dir = Path(a.build_dir).resolve() / "gateware"
    lo, hi = (int(x) for x in a.seeds.split("-"))
    seeds = list(range(lo, hi + 1))
    jobs = [(o, s, f"o{i}") for i, o in enumerate(a.opts) for s in seeds]
    with ThreadPoolExecutor(a.jobs) as ex:
        res = list(ex.map(lambda j: run(gw_dir, *j), jobs))
    by_opt = {}
    for (o, s, _), r in zip(jobs, res):
        by_opt.setdefault(o, []).append((s, r))
    print(f"{gw_dir.parent.name}: margin = achieved / target - 1, per seed; worst in []")
    for o, rows in by_opt.items():
        clocks = sorted({c for _, r in rows for c in r})
        print(f"\n  nextpnr {o or '(defaults)'}")
        for c in clocks:
            m = [r[c][0] / r[c][1] - 1 for _, r in rows if c in r]
            target = next(r[c][1] for _, r in rows if c in r)
            cells = " ".join(f"{100 * x:+6.1f}%" for x in m)
            print(f"    {c:11s} {target:6.1f} MHz  {cells}   [{100 * min(m):+.1f}%]  fails {sum(x < 0 for x in m)}/{len(m)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
