"""openEMS model of the Cinch/Johnson 142-0701-201 vertical SMA jack (LO1/LO2, J37/J38 on the LO card) on the as-laid-out board, 2026-11-16.
The jack sits on F.Cu and the 50 ohm GCPW leaves on F.Cu, so the pin through the board (and below it) is an open stub on the line.
Copper (zone fills, pads, tracks, vias) is imported from the saved .kicad_pcb in a window around the jack (--pcb, --ref); beyond
--xcut along the line it continues as the synthetic GCPW into the PML. Refill zones and save in KiCad first.
Variants on top of the imported copper: --antipad R (clear In1/In2/B.Cu around the pin to radius R, incl. the unused inner pads),
--trim (pin and legs cut flush under the board), --gap (flange underside above the F.Cu copper), --neck (narrow line section),
--bfeed (line on B.Cu over In2, the F.Cu track replaced by pour: the pin becomes a through-transition instead of an open stub).
Connector (datasheet p. 1 where given, otherwise ASSUMED): pin dia 1.27 mm, pin and legs 3.94 mm ("A") below the flange underside,
legs 1.02 mm square on a 5.08 mm square; 50 ohm PTFE coax (outer 4.22 mm, er 2.08) down to the flange underside; flange 6.35 mm
square, 1.4 mm thick (ASSUMED: not dimensioned by Cinch); the plated holes (1.5 mm centre, 1.7 mm legs) solder-filled.
Coordinates (mm): origin at the jack centre, x along the line leaving pad 1, z = 0 on top of the laminate (F.Cu from 0 to TCU).
Run with the openEMS venv:  ~/opt/openEMS/venv/bin/python design/openems/sma_vertical_ems.py [--check] [options]
S11 at the coax port (50 ohm) goes to design/openems/results/smav_*.csv."""
import argparse, math, os, re, csv
import numpy as np
from CSXCAD import ContinuousStructure
from openEMS import openEMS
from openEMS.physical_constants import EPS0
from sma_launch_ems import (TCU, R_I, R_O, ER_PTFE, TAND, W_GCPW, G_GCPW, RES, merged, pec_check,
                            footprints, fp_at, loc2brd, copper_window)

PIN_R, A_LEN, LEG_W, LEG_P = 1.27 / 2, 3.94, 1.02, 2.54
FL_W, FL_T = 6.35, 1.4
HOLE_R, LEG_HOLE_R = 1.5 / 2, 1.7 / 2
Z2 = -0.2104; Z3 = Z2 - 0.0152 - 1.065; Z4 = Z3 - 0.0152 - 0.2104
BOARD_T = TCU - Z4 + TCU                                       # laminate + both outer coppers, ~1.57 mm

def import_jack(pcb, ref, xcut, half):
    """Copper around the vertical jack `ref`, model x along the track leaving pad 1 (its far end), y across it."""
    s = open(pcb).read()
    cx, cy, _ = fp_at(footprints(s)[ref])
    best = None
    for m in re.finditer(r'\(segment\s*\(start ([-\d.]+) ([-\d.]+)\)\s*\(end ([-\d.]+) ([-\d.]+)\)\s*\(width ([-\d.]+)\)\s*\(layer "F.Cu"\)', s):
        x1, y1, x2, y2 = map(float, m.groups()[:4])
        for (ax, ay), (bx, by) in (((x1, y1), (x2, y2)), ((x2, y2), (x1, y1))):
            if math.hypot(ax - cx, ay - cy) < 0.05: best = (bx - cx, by - cy)
    L = math.hypot(*best); ux, uy = best[0] / L, best[1] / L
    def b2m(X, Y): return ((X - cx) * ux + (Y - cy) * uy, -(X - cx) * uy + (Y - cy) * ux)
    layers, vias, _, padw = copper_window(s, ref, b2m, (-half, xcut), (-half, half))
    return layers, vias, (cx - 40, cy - 40, ux, uy)

def build(a, sim_path, fmax=20e9):
    FDTD = openEMS(NrTS=a.nts, EndCriteria=a.end)
    tau = 5.4e-11; t0 = 4 * tau                                # DC-free excitation, as in sma_launch_ems.py
    FDTD.SetCustomExcite(f"sin(2*pi*{fmax / 2:.6g}*(t-{t0:.6g}))*exp(-((t-{t0:.6g})/{tau:.6g})^2)", fmax / 2, fmax)
    FDTD.SetBoundaryCond(["MUR", "PML_8", "MUR", "MUR", "MUR", "PML_8"])
    CSX = ContinuousStructure(); FDTD.SetCSX(CSX)
    mesh = CSX.GetGrid(); mesh.SetDeltaUnit(1e-3)
    pec = CSX.AddMetal("pec")
    fr4 = CSX.AddMaterial("fr4", epsilon=a.er, kappa=2 * math.pi * 5.8e9 * EPS0 * a.er * TAND)
    ptfe = CSX.AddMaterial("ptfe", epsilon=ER_PTFE)
    air = CSX.AddMaterial("air", epsilon=1.0)
    H, XC = a.half, a.xcut
    X0, X1 = -H - 3.0, XC + 10.0; xport = X1 - 6.0                          # 2 mm of air between the board and the MUR walls
    prot = 0.0 if a.trim else max(A_LEN - a.gap - BOARD_T, 0.0)              # pin/legs below the bottom copper
    zfl = TCU + a.gap                                                         # flange underside
    if a.gap <= 0.05:                                                         # flange on the solder mask: fill the gap with mask (er 3.8, lossy);
        mask = CSX.AddMaterial("mask", epsilon=3.8, kappa=2 * math.pi * 5.8e9 * EPS0 * 3.8 * TAND)   # an air gap is a lossless thin cavity
        mask.AddBox([-FL_W / 2, -FL_W / 2, 0], [FL_W / 2, FL_W / 2, zfl], priority=4)                # that never rings down
    ZB, ZT = Z4 - prot - 2.0, zfl + FL_T + 6.0
    fr4.AddBox([-H - 1, -H - 1, Z4], [X1, H + 1, 0], priority=1)            # MUR walls next to lossy FR4 went unstable (energy grew)
    layers, vias, info = import_jack(a.pcb, a.ref, XC, H)
    print(f"{a.ref} at display ({info[0]:.2f}, {info[1]:.2f}), line direction ({info[2]:.2f}, {info[3]:.2f}); "
          + ", ".join(f"{k} {len(v)} polygons" for k, v in layers.items()) + f"; {len(vias)} vias")
    for poly in layers["F.Cu"]: pec.AddLinPoly(np.array(poly).T, "z", 0, TCU, priority=10)
    for lay, z in (("In1.Cu", Z2), ("In2.Cu", Z3), ("B.Cu", Z4)):
        for poly in layers[lay]: pec.AddPolygon(np.array(poly).T, "z", z, priority=20)
    if a.antipad:                                                             # clear the inner layers and B.Cu around the pin
        for z in (Z2, Z3, Z4): fr4.AddCylinder([0, 0, z - 0.001], [0, 0, z + 0.001], a.antipad, priority=25)
    gy = W_GCPW / 2 + G_GCPW
    if a.bfeed:                                                               # F.Cu track replaced by pour (cleared around the pin below);
        pec.AddBox([0, -gy, 0], [X1, gy, TCU], priority=10)                   # line on B.Cu over In2 instead
        fr4.AddBox([0, -gy, Z4 - 0.001], [X1, gy, Z4 + 0.001], priority=25)
        pec.AddBox([0, -W_GCPW / 2, Z4], [xport, W_GCPW / 2, Z4], priority=26)
        pec.AddCylinder([0, 0, Z4 - 0.001], [0, 0, Z4 + 0.001], 1.025, priority=26)
    if a.l1void:                                                              # F.Cu pour cleared to this radius (pad and line kept)
        air.AddCylinder([0, 0, 0], [0, 0, TCU], a.l1void, priority=11)
        pec.AddCylinder([0, 0, 0], [0, 0, TCU], 1.025, priority=12)
        if not a.bfeed: pec.AddBox([0, -W_GCPW / 2, 0], [a.l1void + 0.1, W_GCPW / 2, TCU], priority=12)
    # synthetic GCPW beyond the window: planes, pour at the GCPW gap, fence vias
    for z in (Z2, Z3, Z4): pec.AddBox([XC, -H - 1, z], [X1, H + 1, z], priority=20)
    for s in (-1, 1): pec.AddBox([XC, s * gy, 0], [xport, s * (H + 1), TCU], priority=10)
    if not a.bfeed: pec.AddBox([XC, -W_GCPW / 2, 0], [xport, W_GCPW / 2, TCU], priority=10)
    vias = list(vias) + [(x, s * (gy + 0.45), 0.3) for s in (-1, 1) for x in np.arange(XC + 0.75, xport - 1.0, 1.5)]
    for vx, vy, d in vias: pec.AddBox([vx - d / 2, vy - d / 2, Z4], [vx + d / 2, vy + d / 2, TCU], priority=10)
    if a.neck:                                                                # narrow section of the line: length x width after the pad
        L, w = a.neck
        air.AddBox([1.025, -W_GCPW / 2, 0], [1.025 + L, W_GCPW / 2, TCU], priority=13)
        pec.AddBox([1.0, -w / 2, 0], [1.025 + L, w / 2, TCU], priority=14)
    # pin: solder-filled plated hole through the board, then the bare pin below; legs the same
    pec.AddCylinder([0, 0, Z4], [0, 0, TCU], HOLE_R, priority=30)
    if prot > 0: pec.AddCylinder([0, 0, Z4 - prot], [0, 0, Z4], PIN_R, priority=30)
    legs = [(sx * LEG_P, sy * LEG_P) for sx in (-1, 1) for sy in (-1, 1)]
    for lx, ly in legs:
        pec.AddCylinder([lx, ly, Z4], [lx, ly, TCU], LEG_HOLE_R, priority=30)
        pec.AddBox([lx - LEG_W / 2, ly - LEG_W / 2, Z4 - prot], [lx + LEG_W / 2, ly + LEG_W / 2, zfl], priority=30)
    # flange, body, PTFE coax; the coax port runs from the top PML down to just above the flange
    pec.AddBox([-FL_W / 2, -FL_W / 2, zfl], [FL_W / 2, FL_W / 2, zfl + FL_T], priority=5)
    pec.AddCylinder([0, 0, zfl + FL_T], [0, 0, ZT], 7.92 / 2, priority=5)
    ptfe.AddCylinder([0, 0, zfl], [0, 0, ZT], R_O, priority=6)
    pec.AddCylinder([0, 0, TCU], [0, 0, ZT], R_I, priority=7)
    # mesh
    f = a.fine
    rr = [HOLE_R, R_I, R_O, 1.025, 1.025 + 0.25, FL_W / 2] + ([a.antipad] if a.antipad else []) + ([a.l1void] if a.l1void else [])
    lg = [LEG_P - LEG_HOLE_R, LEG_P + LEG_HOLE_R, LEG_P - 1.125, LEG_P + 1.125]
    mx = [X0, X1, XC, xport] + [s * v for s in (-1, 1) for v in rr + lg] + [v[0] + s * v[2] / 2 for v in vias for s in (-1, 1)]
    if a.neck: mx += [1.025, 1.025 + a.neck[0]]
    my = [-H - 3, H + 3] + [s * v for s in (-1, 1) for v in rr + lg + [W_GCPW / 2, gy]] + [v[1] + s * v[2] / 2 for v in vias for s in (-1, 1)]
    my += [s * v for s in (-1, 1) for v in (W_GCPW / 2 - f / 3, W_GCPW / 2 + 2 * f / 3)]
    if a.neck: my += [s * a.neck[1] / 2 for s in (-1, 1)]
    fx = list(np.arange(-FL_W / 2 - 0.5, XC + 1.0, f)); fy = list(np.arange(-FL_W / 2 - 0.5, FL_W / 2 + 0.5, f))
    mz = [ZB, ZT, 0, TCU, zfl, zfl + FL_T, Z2, Z3, Z4, Z4 - prot]
    fz = list(np.linspace(Z4, 0, 9)) + list(np.arange(zfl, zfl + FL_T + 1.0, 0.15)) + list(np.arange(Z4 - prot - 0.5, Z4, 0.15))
    mesh.AddLine("x", merged(mx, fx, tol_f=f / 2)); mesh.AddLine("y", merged(my, fy, tol_f=f / 2)); mesh.AddLine("z", merged(mz, fz, tol_f=0.05))
    for d in "xyz": mesh.SmoothMeshLines(d, 0.3, 1.3)
    nx, ny, nz = (len(mesh.GetLines(d)) for d in "xyz")
    print(f"mesh {nx} x {ny} x {nz} = {nx * ny * nz / 1e6:.2f} M cells; pin below the board {prot:.2f} mm")
    ports = [FDTD.AddCoaxialPort(1, pec, ptfe, [0, 0, ZT], [0, 0, zfl + FL_T + 0.5], "z", R_I, R_O, R_O + 0.3,
                                 excite=1, FeedShift=2.0, MeasPlaneShift=3.5, priority=8),
             FDTD.AddMSLPort(2, pec, [X1, -W_GCPW / 2, Z4 if a.bfeed else 0], [xport, W_GCPW / 2, Z3 if a.bfeed else Z2], "x", "z",
                             MeasPlaneShift=4.0, priority=30 if a.bfeed else 10)]
    return FDTD, ports

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pcb", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "hw", "radar_lo", "radar_lo.kicad_pcb"))
    ap.add_argument("--ref", default="J37"); ap.add_argument("--er", type=float, default=4.4)
    ap.add_argument("--xcut", type=float, default=6.0, help="import window along the line"); ap.add_argument("--half", type=float, default=6.0)
    ap.add_argument("--antipad", type=float, default=None, help="clear In1/In2/B.Cu around the pin to this radius")
    ap.add_argument("--l1void", type=float, default=None, help="clear the F.Cu pour around the pin to this radius")
    ap.add_argument("--trim", action="store_true", help="pin and legs cut flush with the bottom copper")
    ap.add_argument("--gap", type=float, default=0.0, help="flange underside above the F.Cu copper (ASSUMED 0)")
    ap.add_argument("--bfeed", action="store_true", help="line on B.Cu over In2 instead of F.Cu (pin = through-transition)")
    ap.add_argument("--neck", type=float, nargs=2, default=None, metavar=("LEN", "W"), help="narrow line section after the pad")
    ap.add_argument("--fine", type=float, default=0.06); ap.add_argument("--out", default="/tmp/radar_ems")
    ap.add_argument("--nts", type=int, default=200000); ap.add_argument("--tag", default="")
    ap.add_argument("--end", type=float, default=1e-4, help="end criterion (energy ratio); the unstitched planes ring down slowly")
    ap.add_argument("--check", action="store_true"); ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    if a.gap < 0.02: a.gap = 0.02                                             # solder mask between the flange and the track
    if a.bfeed and not a.l1void: a.l1void = 1.276                             # as-built pour clearance around the pad
    tag = (f"smav_{a.ref}_er{a.er:.2f}" + (f"_ap{a.antipad:.2f}" if a.antipad else "") + (f"_l1v{a.l1void:.2f}" if a.l1void else "")
           + ("_bfeed" if a.bfeed else "") + ("_trim" if a.trim else "") + f"_gap{a.gap:.2f}" + (f"_neck{a.neck[0]:.2f}x{a.neck[1]:.2f}" if a.neck else "") + a.tag)
    sim = os.path.join(a.out, tag); os.makedirs(sim, exist_ok=True); os.makedirs(RES, exist_ok=True)
    FDTD, ports = build(a, sim)
    if a.dry: return
    if a.check:
        FDTD.Run(sim, setup_only=True, debug_PEC=True, verbose=0)
        pec_check(os.path.join(sim, "PEC_dump.vtp"), sig_pt=(a.xcut + 1.0, 0.0, Z4 if a.bfeed else TCU),
                  gnd_pt=(a.xcut + 1.0, 3.0, TCU if a.bfeed else Z4)); return
    FDTD.Run(sim, cleanup=True, verbose=0, numThreads=os.cpu_count())
    f = np.linspace(0.5e9, 20e9, 391)
    for p in ports: p.CalcPort(sim, f, ref_impedance=50)
    s11 = ports[0].uf_ref / ports[0].uf_inc; s21 = ports[1].uf_ref / ports[0].uf_inc
    db11, db21 = 20 * np.log10(abs(s11)), 20 * np.log10(abs(s21)); vswr = (1 + abs(s11)) / (1 - abs(s11))
    k = np.argmin(abs(f - 5.8e9))
    print(f"{tag}: at 5.8 GHz S11 {db11[k]:.1f} dB (VSWR {vswr[k]:.2f}), S21 {db21[k]:.2f} dB")
    for lim in (6e9, 12e9, 18e9):
        m = f <= lim; print(f"  worst up to {lim / 1e9:.0f} GHz: S11 {db11[m].max():.1f} dB")
    with open(os.path.join(RES, f"{tag}.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(("f_GHz", "S11_dB", "S21_dB", "VSWR"))
        w.writerows([[f"{v:.5g}" for v in r] for r in zip(f / 1e9, db11, db21, vswr)])

if __name__ == "__main__":
    main()
