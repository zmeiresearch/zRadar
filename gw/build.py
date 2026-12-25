"""Build (and load) the radar carrier gateware.

    .venv/bin/python -I gw/build.py [--variant carrier|extboard] [--ext-uart serial|serialx] [--baud 115200] [--build] [--load]

Without --build only the Verilog and csr.csv are generated (no FPGA tools needed). Output: gw/build/<variant>/ (git-ignored);
the host reads gw/build/<variant>/csr.csv. FPGA tools come from OSS CAD Suite, located by $OSS_CAD_SUITE (default
~/opt/oss-cad-suite), and are put on PATH for this process only. --load writes SRAM (volatile) with openFPGALoader through the
carrier's FT2232H (channel A JTAG); flash programming comes later.
"""
import argparse
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

GW = Path(__file__).resolve().parent
sys.path.insert(0, str(GW))

from litex.soc.integration.builder import Builder  # noqa: E402

from radar_gw.platform import Platform  # noqa: E402
from radar_gw.netcfg import parse_mac  # noqa: E402
from radar_gw.soc import RadarSoC  # noqa: E402
from timing_sweep import PNR_TIMEOUT_MIN, run_timeout  # noqa: E402


def oss_cad_suite():
    root = Path(os.environ.get("OSS_CAD_SUITE", Path.home() / "opt" / "oss-cad-suite"))
    if not (root / "bin" / "nextpnr-ecp5").exists():
        sys.exit(f"nextpnr-ecp5 not found under {root}/bin: set OSS_CAD_SUITE")
    return root


def git_version():
    try:
        h = subprocess.run(["git", "-C", str(GW), "rev-parse", "--short=8", "HEAD"], capture_output=True, text=True, check=True)
        d = subprocess.run(["git", "-C", str(GW), "status", "--porcelain", "--untracked-files=no"],   # untracked files
                           capture_output=True, text=True, check=True)                       # are not built in
        return int(h.stdout.strip(), 16), int(bool(d.stdout.strip()))
    except (subprocess.CalledProcessError, FileNotFoundError, ValueError):
        return 0, 1


def timing_report(log):
    """Print the final 'Max frequency' line per clock from the nextpnr log; True if all pass."""
    final = {}
    if not log.exists():
        print(f"no nextpnr log at {log}")
        return False
    for line in log.read_text(errors="replace").splitlines():
        m = re.search(r"Max frequency for clock\s+'([^']+)':\s+([\d.]+) MHz \((PASS|FAIL) at ([\d.]+) MHz\)", line)
        if m:
            final[m[1].strip()] = (float(m[2]), m[3], float(m[4]))
    for clk, (fmax, verdict, target) in final.items():
        print(f"  {verdict}  {fmax:7.2f} MHz (target {target:.2f})  {clk}")
    return bool(final) and all(v[1] == "PASS" for v in final.values())


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--variant", choices=("carrier", "extboard"), default="carrier")
    ap.add_argument("--ext-uart", choices=("serial", "serialx"), default="serial", help="extension-board UART pins (serial = Colorlight i5 board, confirmed 2026-12-18)")
    ap.add_argument("--baud", type=int, default=115_200, help="UART baud rate (default %(default)s; register traffic only, sample data goes over Ethernet)")
    ap.add_argument("--sys-clk", type=float, default=40e6,
                    help="sys clock (default 40 MHz: LiteEth 32-bit datapath needs >= 31.25 MHz for GbE line rate; 50 MHz failed timing)")
    ap.add_argument("--eth-phy", type=int, choices=(0, 1), default=1,
                    help="module PHY (LiteX index) for Etherbone + UDP stream (default 1 = SODIMM 15-35 = carrier J20, "
                         "measured on the i5 board 2026-12-18)")
    ap.add_argument("--no-eth", action="store_true", help="build without Ethernet (G0/G1 only)")
    ap.add_argument("--eth-ip", default="192.168.1.50", help="default board IP (changeable at run time: net_ registers, "
                    "radarhost net)")
    ap.add_argument("--eth-mac", default=None, help="default board MAC, e.g. 10:e2:d5:00:00:02 (default 10:e2:d5:00:00:00; "
                    "give every board on one network its own)")
    ap.add_argument("--eth-tx-pll", action="store_true", help="RGMII transmit clock from the PLL instead of the receive clock")
    ap.add_argument("--eth-tx", choices=("fe", "stock"), default="fe",
                    help="LiteEth transmit CDC: fe = own FIFO + serializer (eth_timing.py, default), stock = LiteEth's own "
                         "(fails Ethernet timing on most seeds)")
    ap.add_argument("--no-adc", action="store_true", help="without G3/G4 (AFE receiver, decimator, capture)")
    ap.add_argument("--pnr-opts", default="", help="extra nextpnr options, e.g. '--router router2 --placer sa'")
    ap.add_argument("--seed", type=int, default=1, help="first nextpnr placement seed (default %(default)s)")
    ap.add_argument("--try-seeds", type=int, default=4, help="seeds to try until timing is met (default %(default)s)")
    ap.add_argument("--pnr-timeout", type=float, default=PNR_TIMEOUT_MIN,
                    help="minutes per nextpnr run before it is killed and the next seed is tried (default %(default)s; "
                         "a router livelock was seen 2026-12-24)")
    ap.add_argument("--out", help="output directory (default gw/build/<variant>)")
    ap.add_argument("--build", action="store_true", help="synthesise, place and route, pack the bitstream")
    ap.add_argument("--load", action="store_true", help="load the bitstream into SRAM with openFPGALoader")
    ap.add_argument("--cable", default="ft2232", help="openFPGALoader cable (default %(default)s: the carrier's FT2232H)")
    a = ap.parse_args(argv)

    if a.build or a.load:
        os.environ["PATH"] = f"{oss_cad_suite() / 'bin'}{os.pathsep}{os.environ['PATH']}"
    git_hash, dirty = git_version()
    platform = Platform(variant=a.variant, ext_uart=a.ext_uart)
    soc = RadarSoC(platform, sys_clk_freq=a.sys_clk, uart_baud=a.baud, git_hash=git_hash, dirty=dirty,
                   eth_phy=None if a.no_eth else a.eth_phy, eth_ip=a.eth_ip,
                   eth_mac=None if a.eth_mac is None else parse_mac(a.eth_mac),
                   eth_tx_pll=a.eth_tx_pll, eth_tx=a.eth_tx, with_adc=not a.no_adc)
    out = Path(a.out).resolve() if a.out else GW / "build" / a.variant
    platform.toolchain._pnr_opts = f"--log radar_gw_pnr.log {a.pnr_opts}"     # LiteX writes no nextpnr log by default (private attr)
    builder = Builder(soc, output_dir=str(out), csr_csv=str(out / "csr.csv"), compile_software=False)
    # LiteX only writes the files; this script runs the steps, so that nextpnr can be killed on a timeout and the
    # bitstream is packed only for a seed that met timing
    builder.build(run=False, build_name="radar_gw", seed=a.seed)
    if a.build:
        gw_dir = out / "gateware"
        script = [l for l in (gw_dir / "build_radar_gw.sh").read_text().splitlines() if l and not l.startswith(("#", "set "))]
        synth = [l for l in script if l.startswith("yosys")]
        pnr = next(l for l in script if l.startswith("nextpnr"))
        pack = next(l for l in script if l.startswith("ecppack"))
        for stale in ("radar_gw.bit", "radar_gw.svf"):      # a failed build must not leave an older bitstream to load
            (gw_dir / stale).unlink(missing_ok=True)
        for line in synth:
            subprocess.run(shlex.split(line), cwd=gw_dir, check=True, stdout=subprocess.DEVNULL)
        log = gw_dir / "radar_gw_pnr.log"
        ok = False
        # The Ethernet RX domain closes with only a few % margin, so placement luck matters: on a failure (or a timeout)
        # rerun place-and-route only, on the same synthesised netlist, with the next seed.
        for seed in range(a.seed, a.seed + a.try_seeds):
            log.unlink(missing_ok=True)
            cmd = shlex.split(re.sub(r"--seed \d+", f"--seed {seed}", pnr))
            res = run_timeout(cmd, gw_dir, a.pnr_timeout * 60)
            if res is None:
                print(f"seed {seed}: nextpnr exceeded {a.pnr_timeout:g} min, killed")
                continue
            if not res:
                print(f"seed {seed}: nextpnr failed (see {log})")
                continue
            print(f"seed {seed}:")
            if timing_report(log):
                ok = True
                break
        if not ok:
            sys.exit("TIMING FAILED on every seed tried: no bitstream written")
        subprocess.run(shlex.split(pack), cwd=gw_dir, check=True, stdout=subprocess.DEVNULL)
        print(f"timing met with seed {seed}")
    if a.load:
        bit = out / "gateware" / "radar_gw.bit"
        subprocess.run(["openFPGALoader", "-c", a.cable, str(bit)], check=True)
    print(f"git {git_hash:08x}{' (dirty)' if dirty else ''}; outputs in {out}")


if __name__ == "__main__":
    main()
