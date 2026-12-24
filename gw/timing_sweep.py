"""Timing margin study: rerun nextpnr on an existing synthesised build over option sets x seeds (no bitstream written).

    .venv/bin/python -I gw/timing_sweep.py <build dir> [--seeds 1-5] [--opts "" "--router router2" "--placer sa"] [--jobs 4]
                                           [--timeout 20]

<build dir> is a build.py output directory (its gateware/radar_gw.json and .lpf are reused). Prints, per option set, the
achieved frequency of every clock per seed and the worst margin; a run that exceeds --timeout minutes (router livelock, seen
2026-12-24: 8 million rip-up iterations on the last 5 arcs) is killed and listed as a timeout. FPGA tools from $OSS_CAD_SUITE (default ~/opt/oss-cad-suite).
"""
import argparse
import os
import re
import shlex
import signal
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

PNR_BASE = "--45k --package CABGA381 --speed 6 --timing-allow-fail"
PNR_TIMEOUT_MIN = 20      # a normal run takes 3-8 min on mbp14 (4 in parallel)
LINE = re.compile(r"Max frequency for clock\s+'([^']+)':\s+([\d.]+) MHz \((PASS|FAIL) at ([\d.]+) MHz\)")
def short(clk):
    """Readable clock name: '$glbnet$eth_clocks0_rx$TRELLIS_IO_IN' -> 'eth_clocks0_rx'."""
    return clk.replace("$glbnet$", "").replace("$TRELLIS_IO_IN", "").replace("crg_", "")


def run_timeout(cmd, cwd, timeout_s, quiet=True):
    """Run cmd (list) in its own process group and kill the whole group after timeout_s (the OSS CAD Suite nextpnr-ecp5 is a
    bash wrapper, so killing only the child would leave nextpnr running). Returns True (exit 0), False (error) or None (timeout)."""
    out = subprocess.DEVNULL if quiet else None
    p = subprocess.Popen(cmd, cwd=cwd, start_new_session=True, stdout=out, stderr=out)
    try:
        return p.wait(timeout=timeout_s) == 0
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
        return None


def run(gw_dir, opts, seed, tag, timeout_s=PNR_TIMEOUT_MIN * 60):
    log = gw_dir / f"sweep_{tag}_s{seed}.log"
    log.unlink(missing_ok=True)
    nextpnr = Path(os.environ.get("OSS_CAD_SUITE", Path.home() / "opt" / "oss-cad-suite")) / "bin" / "nextpnr-ecp5"
    cmd = [str(nextpnr), "--json", "radar_gw.json", "--lpf", "radar_gw.lpf", *PNR_BASE.split(), "--seed", str(seed),
           *shlex.split(opts), "--log", log.name]
    if run_timeout(cmd, gw_dir, timeout_s) is None:
        return None                               # timed out: the log holds only pre-route estimates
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
    ap.add_argument("--timeout", type=float, default=PNR_TIMEOUT_MIN, help="minutes per nextpnr run (default %(default)s)")
    a = ap.parse_args(argv)
    gw_dir = Path(a.build_dir).resolve() / "gateware"
    lo, hi = (int(x) for x in a.seeds.split("-"))
    seeds = list(range(lo, hi + 1))
    jobs = [(o, s, f"o{i}") for i, o in enumerate(a.opts) for s in seeds]
    with ThreadPoolExecutor(a.jobs) as ex:
        res = list(ex.map(lambda j: run(gw_dir, *j, timeout_s=a.timeout * 60), jobs))
    by_opt = {}
    for (o, s, _), r in zip(jobs, res):
        by_opt.setdefault(o, []).append((s, r))
    print(f"{gw_dir.parent.name}: margin = achieved / target - 1, per seed; worst in []")
    for o, rows in by_opt.items():
        print(f"\n  nextpnr {o or '(defaults)'}")
        timeouts = [s for s, r in rows if r is None]
        if timeouts:
            print(f"    timed out (> {a.timeout:g} min, killed): seeds {', '.join(map(str, timeouts))}")
        rows = [(s, r) for s, r in rows if r is not None]
        clocks = sorted({c for _, r in rows for c in r})
        for c in clocks:
            m = [r[c][0] / r[c][1] - 1 for _, r in rows if c in r]
            target = next(r[c][1] for _, r in rows if c in r)
            cells = " ".join(f"{100 * x:+6.1f}%" for x in m)
            print(f"    {c:11s} {target:6.1f} MHz  {cells}   [{100 * min(m):+.1f}%]  fails {sum(x < 0 for x in m)}/{len(m)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
