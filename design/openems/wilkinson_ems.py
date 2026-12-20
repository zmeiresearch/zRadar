"""openEMS models for the LO card Wilkinson splitters W0/W2 (2026-11-07).
Stack-up JLC04161H-7628, top layer only: L1 traces (zero-thickness PEC) on prepreg 0.2104 mm (er 4.4, tan d 0.02) over a solid
L2 ground (PEC bottom boundary); optional solder mask 0.03 mm, er 3.8, over everything (JLC: 1.2 mil over the substrate).
Cases:
  line  straight 0.164 mm line between two MSL ports -> characteristic impedance and eeff (checks the model against JLC's 70.7 ohm)
  wilk  ring Wilkinson: 50 ohm microstrip feed from -y into the junction at the bottom of the ring, two semicircular 70.7 ohm arms,
        0402 pads at the top with a lumped 100 ohm resistor across the pad gap, 50 ohm outputs leaving upwards and turning to +-x.
Run with the openEMS venv:  ~/opt/openEMS/venv/bin/python design/openems/wilkinson_ems.py wilk --arm 7.05 [--mask] [--out DIR]
Results (S-parameters as .csv, optional .png) go to design/openems/results/; the bulky field data stays in --out (default /tmp)."""
import argparse, math, os, csv
import numpy as np
from CSXCAD import ContinuousStructure
from openEMS import openEMS
from openEMS.physical_constants import EPS0

H, ER, TAND, F0 = float(os.environ.get("EMS_H", 0.2104)), float(os.environ.get("EMS_ER", 4.4)), 0.02, 5.8e9
W50, W70 = 0.358, float(os.environ.get("EMS_W", 0.164))     # EMS_* overrides: model validation runs only                 # JLC calculator (plain microstrip, mask included in JLC's model)
MASK_T, MASK_ER, MASK_TOP = 0.035, 3.8, 0.015  # JLC: 0.03 mm over the laminate (0.035 here: no 5 um z cell next to the copper top), 0.015 mm over the copper
TCU = float(os.environ.get("EMS_TCU", "0.035"))  # 1 oz outer copper (traces are modelled as 35 um thick boxes / extruded polygons)
PAD_W, PAD_L, PAD_PITCH = 0.54, 0.64, 1.02   # KiCad R_0402_1005Metric pads (x size along the resistor, y size), centre pitch
RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")

def arc_poly(R, a0, a1, w, n=64):
    """Polygon of an arc track (centreline radius R, angles a0..a1 in rad, width w), as 2 x N array for AddPolygon."""
    a = np.linspace(a0, a1, n)
    outer = [((R + w / 2) * math.cos(t), (R + w / 2) * math.sin(t)) for t in a]
    inner = [((R - w / 2) * math.cos(t), (R - w / 2) * math.sin(t)) for t in a[::-1]]
    pts = np.array(outer + inner).T
    return pts

def build(case, arm, mask, sim_path, excite=1, fmax=12e9):
    FDTD = openEMS(NrTS=400000, EndCriteria=1e-5)
    FDTD.SetGaussExcite(fmax / 2, fmax / 2)
    # PEC at z = 0 is the L2 ground. Lines must end in a PML (MUR assumes the vacuum phase velocity and reflects a quasi-TEM wave at
    # about c/1.8); the PML is 8 cells (2 mm at the 0.25 mm edge mesh), so feed and measurement planes sit further in than that.
    FDTD.SetBoundaryCond(["MUR", "MUR", "PML_8", "PML_8", "PEC", "MUR"] if case == "line" else ["PML_8", "PML_8", "PML_8", "MUR", "PEC", "MUR"])
    CSX = ContinuousStructure(); FDTD.SetCSX(CSX)
    mesh = CSX.GetGrid(); mesh.SetDeltaUnit(1e-3)
    kappa = 2 * math.pi * F0 * EPS0 * ER * TAND
    sub = CSX.AddMaterial("prepreg", epsilon=ER, kappa=kappa)
    cu = CSX.AddMetal("L1")
    pspec = []
    if case == "line":
        L = 30.0
        x0, x1, y0, y1 = -3.0, 3.0, -L / 2, L / 2
        cu.AddBox([-W70 / 2, y0, H], [W70 / 2, y1, H + TCU], priority=10)
        top_shapes = [("box", [-W70 / 2 - 0.02, y0, H + TCU], [W70 / 2 + 0.02, y1, H + TCU + MASK_TOP])]
        # MSL port boxes run from the strip (z = H) down to the ground (z = 0), as in the openEMS MSL tutorial
        pspec.append((1, cu, [-W70 / 2, y0, H], [W70 / 2, y0 + 8, 0], "y", "z", dict(excite=-1, FeedShift=2.5, MeasPlaneShift=4.5, priority=10)))
        pspec.append((2, cu, [-W70 / 2, y1, H], [W70 / 2, y1 - 8, 0], "y", "z", dict(MeasPlaneShift=4.5, priority=10)))
        r = float(os.environ.get("EMS_FINE", "0.02"))
        xs = [0] + [s * (W70 / 2 + d) for s in (-1, 1) for d in (2 * r / 3, -r / 3)]; ys = [y0, y1]
    else:
        # ring: junction at the bottom (angle -90 deg), pads at the top at x = +-PAD_PITCH/2; arm = arc from the junction to the pad centre
        R = arm / math.pi
        for _ in range(20):                                    # solve R * (pi - asin(p/R)) = arm
            R = arm / (math.pi - math.asin(PAD_PITCH / 2 / R))
        d = math.asin(PAD_PITCH / 2 / R)
        top = math.pi / 2
        top_shapes = []
        for a0, a1 in ((-math.pi / 2, top - d), (top + d, 3 * math.pi / 2)):          # right arm (to the +x pad), left arm
            cu.AddLinPoly(arc_poly(R, a0, a1, W70), "z", H, TCU, priority=10)
            top_shapes.append(("poly", arc_poly(R, a0, a1, W70 + 0.04)))
        py = R * math.cos(d)
        for s in (-1, 1):
            cu.AddBox([s * PAD_PITCH / 2 - PAD_W / 2, py - PAD_L / 2, H], [s * PAD_PITCH / 2 + PAD_W / 2, py + PAD_L / 2, H + TCU], priority=10)
        gap0, gap1 = PAD_PITCH / 2 - PAD_W / 2, -(PAD_PITCH / 2 - PAD_W / 2)
        res = CSX.AddLumpedElement("Riso", ny="x", caps=True, R=100.0)
        res.AddBox([gap1, py - PAD_L / 2 + 0.07, H + TCU], [gap0, py + PAD_L / 2 - 0.07, H + TCU], priority=5)
        # feed from -y into the junction
        yj = -R; LF = 9.0
        cu.AddBox([-W50 / 2, yj - LF + 7, H], [W50 / 2, yj + W70 / 2, H + TCU], priority=10)   # thick copper only beyond the port (the port draws its own thin strip)
        pspec.append((1, cu, [-W50 / 2, yj - LF, H], [W50 / 2, yj - LF + 7, 0], "y", "z", dict(excite=-1 if excite == 1 else 0, FeedShift=2.5, MeasPlaneShift=4.5, priority=10)))
        # outputs: up from each pad by UP, then outwards along +-x to the ports
        UP, LO = 1.0, 9.0
        yt = py + PAD_L / 2 + UP
        for k, s in ((2, 1), (3, -1)):
            xc = s * PAD_PITCH / 2
            cu.AddBox([xc - W50 / 2, py, H], [xc + W50 / 2, yt + W50 / 2, H + TCU], priority=10)
            xe = xc + s * LO
            cu.AddBox([xc, yt - W50 / 2, H], [xe - s * 7, yt + W50 / 2, H + TCU], priority=10)
            pspec.append((k, cu, [xe, yt - W50 / 2, H], [xe - s * 7, yt + W50 / 2, 0], "x", "z", dict(excite=-1 if excite == k else 0, FeedShift=2.5, MeasPlaneShift=4.5, priority=10)))
        x0, x1 = -(PAD_PITCH / 2 + LO), PAD_PITCH / 2 + LO
        y0, y1 = yj - LF, yt + W50 / 2 + 1.5
        xs = [-W50 / 2, W50 / 2, -PAD_PITCH / 2, PAD_PITCH / 2, gap0, gap1]
        ys = [yj, py, yt]
        print(f"ring: centreline radius {R:.3f} mm (diameter {2 * R:.3f}), arm arc to the pad centre {arm:.3f} mm, pads at y = {py:.3f}")
    pad = 2.0
    if case == "wilk": pad = 0.0
    sub.AddBox([x0 - pad, y0, 0], [x1 + pad, y1, H], priority=1)
    if mask:
        mk = CSX.AddMaterial("mask", epsilon=MASK_ER)
        mk.AddBox([x0 - pad, y0, H], [x1 + pad, y1, H + MASK_T], priority=2)          # copper (priority 10) overrides it inside the traces
        for s in top_shapes:
            if s[0] == "box": mk.AddBox(s[1], s[2], priority=2)
            else: mk.AddLinPoly(s[1], "z", H + TCU, MASK_TOP, priority=2)
    # mesh: fine (0.04 mm) over the metal region, z: 4 cells in the prepreg, air up to ~3 mm
    fine = 0.04
    xb = (x0 - pad - 1.5, x1 + pad + 1.5) if case == "line" else (x0, x1)    # wilk: output lines must run into the x PML (else they end open)
    mesh.AddLine("x", np.r_[xb[0], xb[1], xs, np.arange(min(xs + [x0]), max(xs + [x1]), 0.5)])
    mesh.AddLine("y", np.r_[y0, y1, ys, np.arange(y0, y1, 0.25)])
    mesh.AddLine("z", np.r_[0, np.linspace(0, H, 5), H + MASK_T, H + TCU, H + TCU + MASK_TOP, 3.0])
    if case == "wilk":
        mesh.AddLine("x", np.arange(-R - 0.3, R + 0.3, fine)); mesh.AddLine("y", np.arange(-R - 0.3, R + 0.9, fine))
    else:
        fx = float(os.environ.get("EMS_FINE", "0.02"))
        mesh.AddLine("x", np.arange(-0.3, 0.301, fx))
    mesh.SmoothMeshLines("x", 0.25, 1.3); mesh.SmoothMeshLines("y", 0.25, 1.3); mesh.SmoothMeshLines("z", 0.3, 1.4)
    print("mesh cells:", len(mesh.GetLines("x")), "x", len(mesh.GetLines("y")), "x", len(mesh.GetLines("z")))
    ports = []
    for args in pspec:
        num, metal, start, stop, pdir, edir = args[:6]; kw = args[6] if len(args) > 6 else {}
        ports.append(FDTD.AddMSLPort(num, metal, start, stop, pdir, edir, **kw))
    return FDTD, ports

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("case", choices=("line", "wilk")); ap.add_argument("--arm", type=float, default=7.05)
    ap.add_argument("--mask", action="store_true"); ap.add_argument("--out", default="/tmp/radar_ems")
    ap.add_argument("--excite", type=int, default=1, help="wilk: excited port (1 = input; 2 = output, for S22 and the isolation S32)")
    a = ap.parse_args()
    tag = f"{a.case}{'_mask' if a.mask else ''}{'' if a.case == 'line' else f'_arm{a.arm:.2f}_p{a.excite}'}"
    sim = os.path.join(a.out, tag); os.makedirs(sim, exist_ok=True); os.makedirs(RES, exist_ok=True)
    FDTD, ports = build(a.case, a.arm, a.mask, sim, a.excite)
    FDTD.Run(sim, cleanup=True, verbose=0)
    f = np.linspace(3e9, 9e9, 241)
    for p in ports: p.CalcPort(sim, f, ref_impedance=None if a.case == "line" else 50)   # line: Z_ref = extracted line impedance
    rows = []
    if a.case == "line":
        p = ports[0]
        ZL = np.real(p.Z_ref); beta = np.real(p.beta)
        eeff = (beta * 299792458 / (2 * np.pi * f)) ** 2
        k = np.argmin(abs(f - F0))
        print(f"{tag}: Z0 at 5.8 GHz {ZL[k]:.1f} ohm, eeff {eeff[k]:.3f}  (JLC: 70.7 ohm for 0.164 mm)")
        for q in ports: q.CalcPort(sim, f, ref_impedance=50)                      # cross-check: Z0 from the 50-ohm S-parameters of the section
        s11 = ports[0].uf_ref / ports[0].uf_inc; s21 = ports[1].uf_ref / ports[0].uf_inc
        zs = 50 * np.sqrt(((1 + s11) ** 2 - s21 ** 2) / ((1 - s11) ** 2 - s21 ** 2))
        m = (f > 3.5e9) & (f < 8.5e9); pk = abs(s11[m]).max(); print(f"  peak |S11| 3.5-8.5 GHz {20 * np.log10(pk):.1f} dB -> Z0 = {50 * math.sqrt((1 + pk) / (1 - pk)):.1f} ohm (lossless estimate); |S21| at 5.8 GHz {20 * np.log10(abs(s21[k])):.2f} dB")
        print(f"  Z0 from S-parameters at 5.8 GHz: {abs(zs[k]):.1f} ohm (median 4-8 GHz {np.median(abs(zs[(f > 4e9) & (f < 8e9)])):.1f})")
        for i in range(len(f)): rows.append((f[i] / 1e9, ZL[i], eeff[i]))
        hdr = ("f_GHz", "Z0_ohm", "eeff")
    else:
        e = a.excite; inc = ports[e - 1].uf_inc
        S = {f"S{j + 1}{e}": ports[j].uf_ref / inc for j in range(3)}
        db = {k: 20 * np.log10(abs(v)) for k, v in S.items()}
        band = (f >= 5.725e9) & (f <= 5.875e9)
        print(f"{tag}: worst over 5.725-5.875 GHz: " + ", ".join(f"{k} {v[band].max():.2f} / {v[band].min():.2f} dB" for k, v in db.items()) + "  (max / min)")
        refl = f"S{e}{e}"
        print(f"  {refl} minimum {db[refl].min():.1f} dB at {f[np.argmin(db[refl])] / 1e9:.3f} GHz")
        keys = list(db)
        for i in range(len(f)): rows.append((f[i] / 1e9, *[db[k][i] for k in keys]))
        hdr = ("f_GHz", *[k + "_dB" for k in keys])
    with open(os.path.join(RES, f"{tag}.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(hdr); w.writerows([[f"{v:.5g}" for v in r] for r in rows])

if __name__ == "__main__":
    main()
