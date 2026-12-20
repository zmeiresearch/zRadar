"""openEMS model of the Cinch/Johnson 142-0701-801 SMA edge launch (TX OUT, J35 on the LO card), 2026-11-14.
Cases:
  vendor  Cinch's own test board (datasheet p. 4): double-sided FR4 1.57 mm, 1 oz, bottom = solid ground, centre pad B = 0.090 in
          (2.29 mm) x E = 0.200 in (5.08 mm) from the board edge, then the 50 ohm microstrip A = 0.103 in (2.62 mm); ground pads
          between C = 0.250 in and D = 0.440 in, E long, each with a 0.018 in plated via 0.035 in beyond the pad end at y = +-0.170 in.
          Datasheet claim to compare with: VSWR "typically less than 1.5 up to 18 GHz".
  ours    the same connector on JLC04161H-7628 (L1 / 0.2104 prepreg / L2 / 1.065 core / L3 / 0.2104 prepreg / L4): L2 and L3 cut
          back under the launch so the pad region references L4, a taper from the launch line to the 0.32 mm / 0.25 mm GCPW over L2.
  board   the launch as laid out: copper (zone fills, pads, tracks, vias) imported from the saved .kicad_pcb (--pcb, --ref J35) in a
          window up to --xcut from the board edge; beyond it the line continues as the synthetic GCPW. Refill zones and save first.
  --check sets the model up only, dumps the meshed PEC edges and checks that the centre conductor is not connected to ground.
Connector (from the datasheet drawing p. 1 where given, otherwise ASSUMED): coax 50 ohm PTFE (inner dia 1.27 mm, outer 4.22 mm,
er 2.08), flange 9.52 x 7.92 mm, 1.65 mm thick, its face on the board edge; contact dia 0.76 mm protruding 4.75 mm and lying on the
centre pad; the step from 1.27 to 0.76 mm is at the flange face by default (--step moves it; ASSUMED: the internal geometry is in the customer drawing only);
legs 1.0 mm wide, 0.5 mm thick, 4.75 mm long, on the ground pads top and bottom (ASSUMED cross-section).
Coordinates (mm): x along the connector axis, board edge at x = 0, board at x > 0; z = 0 on the top of the laminate.
Run with the openEMS venv:  ~/opt/openEMS/venv/bin/python design/openems/sma_launch_ems.py {vendor|ours|board} [--check] [options]
S11 at the coax port (50 ohm reference) goes to design/openems/results/sma_<case>*.csv; field data stays in --out (default /tmp)."""
import argparse, math, os, csv, re, base64, zlib, struct, collections
import numpy as np
from CSXCAD import ContinuousStructure
from openEMS import openEMS
from openEMS.physical_constants import EPS0

IN = 25.4
TCU = 0.035
R_I, ER_PTFE = 1.27 / 2, 2.08
R_O = R_I * math.exp(50 * math.sqrt(ER_PTFE) / 60)            # 50 ohm coax: 2.11 mm
PIN_R, PIN_L = 0.76 / 2, 4.75
FL_T, FL_W, FL_H = 1.65, 9.52, 7.92
LEG_W, LEG_T = 1.0, 0.5
PAD_B, PAD_E, LINE_A = 0.090 * IN, 0.200 * IN, 0.103 * IN
GND_C, GND_D = 0.250 * IN, 0.440 * IN
VIA_Y, VIA_DX, VIA_D, VIA_PAD, NECK = 0.170 * IN, 0.035 * IN, 0.018 * IN, 0.038 * IN, 0.018 * IN
TAND = 0.02
W_GCPW, G_GCPW = 0.32, 0.25                                   # 50 ohm GCPW on L1 over L2 (JLC calculator)
RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")

def merged(edges, fill, tol_e=0.01, tol_f=None):
    """Mesh lines: structure edges first (closer than tol_e merged), then fill lines only where they are > tol_f from every line kept so far,
    so a uniform fill grid never leaves micrometre cells next to an edge (those set the FDTD timestep)."""
    out = []
    for v in sorted(edges):
        if not out or v - out[-1] > tol_e: out.append(v)
    for v in fill:
        if np.min(np.abs(np.array(out) - v)) > tol_f: out.append(v)
    return np.array(out)

def _clip(poly, x0, x1, y0, y1):
    """Sutherland-Hodgman clip of a polygon (list of (x, y)) to a rectangle."""
    def cut(pts, inside, inter):
        out = []
        for i in range(len(pts)):
            p, q = pts[i - 1], pts[i]
            if inside(q):
                if not inside(p): out.append(inter(p, q))
                out.append(q)
            elif inside(p): out.append(inter(p, q))
        return out
    def ix(c):  return lambda p, q: (c, p[1] + (q[1] - p[1]) * (c - p[0]) / (q[0] - p[0]))
    def iy(c):  return lambda p, q: (p[0] + (q[0] - p[0]) * (c - p[1]) / (q[1] - p[1]), c)
    for inside, inter in ((lambda p: p[0] >= x0, ix(x0)), (lambda p: p[0] <= x1, ix(x1)),
                          (lambda p: p[1] >= y0, iy(y0)), (lambda p: p[1] <= y1, iy(y1))):
        if not poly: break
        poly = cut(poly, inside, inter)
    return poly

def loc2brd(px, py, x0, y0, ang):                          # KiCad: y down, rotation counter-clockwise on screen
    c, sn = math.cos(ang), math.sin(ang)
    return x0 + px * c + py * sn, y0 - px * sn + py * c

def footprints(s):
    return {re.search(r'\(property "Reference" "([^"]+)"', m.group(2)).group(1): m.group(2)
            for m in re.finditer(r'\n\t\(footprint "([^"]+)"(.*?)\n\t\)', s, re.S)}

def fp_at(body):
    x, y, *r = [float(v) for v in re.search(r'\n\t\t\(at ([^)]*)\)', body).group(1).split()]
    return x, y, math.radians(r[0] if r else 0.0)

def board_copper(pcb, ref, xcut, half):
    """Copper of the saved KiCad board around the edge launch `ref`, in model coordinates: x inward from the board edge at the
    launch (the footprint's local +y; edge at local y = -2.54), y along the footprint's local x. Window 0 <= x <= xcut, |y| <= half.
    Returns {layer: [polygons]}, vias [(x, y, drill)], the cut-back rule-area bbox and the centre-pad width. Zone fills are taken as
    saved: refill and save in KiCad first. Circular pads are 32-gons; roundrect corners and track end caps are ignored (square)."""
    s = open(pcb).read()
    ax, ay, th = fp_at(footprints(s)[ref])
    ex, ey = loc2brd(0.0, -2.54, ax, ay, th)
    dx, dy = math.sin(th), math.cos(th)                    # local +y in board coordinates (inward)
    ux, uy = math.cos(th), -math.sin(th)                   # local +x in board coordinates
    def b2m(X, Y): return ((X - ex) * dx + (Y - ey) * dy, (X - ax) * ux + (Y - ay) * uy)
    return copper_window(s, ref, b2m, (-1.0, xcut), (-half, half))

def copper_window(s, ref, b2m, xw, yw):
    """Copper of the board text `s` mapped by b2m (board -> model coordinates) and clipped to the window xw x yw (model mm)."""
    fps = footprints(s)
    xcut, half = xw[1], max(abs(yw[0]), abs(yw[1]))
    layers = {"F.Cu": [], "In1.Cu": [], "In2.Cu": [], "B.Cu": []}
    def add(lay, pts_brd):
        # Sutherland-Hodgman leaves zero-width edges along the clip lines where a concave polygon is cut: openEMS samples them as
        # copper if the clip line is a mesh line (it shorted the line to the pour across the gap at x = xcut). Clip 0.02 mm beyond the
        # window, off the mesh lines; the synthetic copper from xcut on overlaps the import by that much.
        poly = _clip([b2m(*p) for p in pts_brd], xw[0], xw[1] + 0.02, yw[0] - 0.02, yw[1] + 0.02)
        if len(poly) >= 3: layers[lay].append(poly)
    for m in re.finditer(r'\n\t\(zone\n(.*?)\n\t\)', s, re.S):
        z = m.group(1)
        if "(keepout" in z: continue
        for f in re.finditer(r'\(filled_polygon\s*\(layer "([^"]+)"\)\s*\(pts(.*?)\)\s*\)', z, re.S):
            if f.group(1) in layers:
                add(f.group(1), [(float(a), float(b)) for a, b in re.findall(r'\(xy ([-\d.]+) ([-\d.]+)\)', f.group(2))])
    padw = None
    for fref, body in fps.items():
        fx, fy, fth = fp_at(body)
        for pm in re.finditer(r'\n\t\t\(pad "([^"]*)" (\w+) (\w+)(.*?)\n\t\t\)', body, re.S):
            num, kind, shape, t = pm.groups()
            at = [float(v) for v in re.search(r'\(at ([^)]*)\)', t).group(1).split()]
            pang = math.radians(at[2]) if len(at) > 2 else fth          # pad angle in the file is absolute
            cx, cy = loc2brd(at[0], at[1], fx, fy, fth)
            w, h = [float(v) for v in re.search(r'\(size ([^)]*)\)', t).group(1).split()]
            lays = re.search(r'\(layers ([^)]*)\)', t).group(1)
            if abs(b2m(cx, cy)[0]) > xcut + 20: continue
            shapes = [[(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]]
            if shape == "circle":                          # a square would reach past the zone clearance and short the pad
                shapes = [[(w / 2 * math.cos(k * math.pi / 16), w / 2 * math.sin(k * math.pi / 16)) for k in range(32)]]
            if shape == "custom":
                shapes += [[(float(a), float(b)) for a, b in re.findall(r'\(xy ([-\d.]+) ([-\d.]+)\)', g)]
                           for g in re.findall(r'\(gr_poly\s*\(pts(.*?)\)', t, re.S)]
            for lay in layers:
                if lay in lays or (kind == "thru_hole" and "*.Cu" in lays):
                    for sh in shapes: add(lay, [loc2brd(u, v, cx, cy, pang) for u, v in sh])
            if fref == ref and num == "1": padw = min(w, h)
    for m in re.finditer(r'\(segment\s*\(start ([-\d.]+) ([-\d.]+)\)\s*\(end ([-\d.]+) ([-\d.]+)\)\s*\(width ([-\d.]+)\)\s*\(layer "([^"]+)"\)', s):
        x1, y1, x2, y2, w = map(float, m.groups()[:5])
        if m.group(6) not in layers: continue
        L = math.hypot(x2 - x1, y2 - y1)
        if L == 0: continue
        nx, ny = -(y2 - y1) / L * w / 2, (x2 - x1) / L * w / 2
        add(m.group(6), [(x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny)])
    vias = []
    for m in re.finditer(r'\(via\s*\(at ([-\d.]+) ([-\d.]+)\)\s*\(size ([\d.]+)\)\s*\(drill ([\d.]+)\)', s):
        x, y = b2m(float(m.group(1)), float(m.group(2)))
        if xw[0] + 0.5 <= x <= xw[1] and yw[0] <= y <= yw[1]: vias.append((x, y, float(m.group(4))))
    cut = None
    for m in re.finditer(r'\n\t\(zone\n(.*?)\n\t\)', s, re.S):
        z = m.group(1)
        if "(keepout" in z and "In1.Cu" in z:
            pts = [b2m(float(a), float(b)) for a, b in re.findall(r'\(xy ([-\d.]+) ([-\d.]+)\)', z)]
            xs, ys = [q[0] for q in pts], [q[1] for q in pts]
            if min(xs) < 1 and max(abs(min(ys)), abs(max(ys))) < half: cut = (min(xs), max(xs), min(ys), max(ys))
    return layers, vias, cut, padw

def pec_check(vtp, sig_pt=(2.0, 0.0, TCU), gnd_pt=None):
    """Read openEMS's PEC_dump.vtp (zlib-compressed inline VTK) and check that the centre conductor (default: pad top at x = 2 mm) is
    not connected to ground (default: L4 sheet): a model with a short gives |S11| ~ 1 that looks like a design result."""
    txt = open(vtp).read(); A = {}
    for m in re.finditer(r'<DataArray type="(\w+)" Name="(\w+)"[^>]*format="binary"[^>]*>\s*(\S+)\s*</DataArray>', txt):
        typ, name, b64 = m.groups()
        nb = struct.unpack('<I', base64.b64decode(b64[:8])[:4])[0]
        hlen = 4 * (3 + nb); hch = ((hlen + 2) // 3) * 4
        hdr = struct.unpack('<%dI' % (3 + nb), base64.b64decode(b64[:hch])[:hlen]); data = base64.b64decode(b64[hch:])
        raw, pos = b"", 0
        for cs in hdr[3:]: raw += zlib.decompress(data[pos:pos + cs]); pos += cs
        A[name] = np.frombuffer(raw, dtype={'Float32': '<f4', 'Float64': '<f8', 'Int32': '<i4', 'Int64': '<i8'}[typ])
    P = A['Points'].reshape(-1, 3) * 1e3; conn = A['connectivity']
    key, inv = np.unique(np.round(P / 1e-4).astype(np.int64), axis=0, return_inverse=True); inv = inv.ravel(); U = key * 1e-4
    parent = np.arange(len(U))
    def find(i):
        while parent[i] != i: parent[i] = parent[parent[i]]; i = parent[i]
        return i
    for k in range(0, len(conn), 2):
        ra, rb = find(inv[conn[k]]), find(inv[conn[k + 1]])
        if ra != rb: parent[ra] = rb
    def comp(pt): return find(int(np.argmin(np.linalg.norm(U - np.array(pt), axis=1))))
    sig = comp(sig_pt)
    gnd = comp(gnd_pt) if gnd_pt else comp((10.0, 5.0, -1.5162)) if np.any(U[:, 2] < -1.5) else comp((10.0, 5.0, -1.57))
    ok = sig != gnd
    print("PEC check:", "centre conductor isolated from ground" if ok else "SHORT: centre conductor connected to ground")
    return ok

def build(a, sim_path, fmax=20e9):
    # Excitation: sine-modulated Gaussian, odd about t0, so it carries no DC. (openEMS's Gaussian pulse has DC content, which left a
    # static charge on the centre conductor: the energy never fell below -13...-28 dB, the end criterion never triggered and a fixed
    # step cap truncated the ring-down on the finer meshes; results before 2026-11-15 10:30 with --nts 30000 are not reliable.)
    # Spectrum within -25 dB of the peak over 1-19 GHz.
    FDTD = openEMS(NrTS=a.nts, EndCriteria=1e-5)
    fine = a.fine
    pw = PAD_B if a.case == "vendor" else a.padw                               # centre pad width
    tau = 5.4e-11; t0 = 4 * tau
    FDTD.SetCustomExcite(f"sin(2*pi*{fmax / 2:.6g}*(t-{t0:.6g}))*exp(-((t-{t0:.6g})/{tau:.6g})^2)", fmax / 2, fmax)
    FDTD.SetBoundaryCond(["PML_8", "PML_8", "MUR", "MUR", "MUR", "MUR"])
    CSX = ContinuousStructure(); FDTD.SetCSX(CSX)
    mesh = CSX.GetGrid(); mesh.SetDeltaUnit(1e-3)
    pec = CSX.AddMetal("pec")
    X0, X1, Y, ZB, ZT = -9.0, 24.0, 12.0, -6.0, 6.0         # domain; the coax runs into the -x PML, the line into the +x PML
    zc = TCU + PIN_R                                          # connector axis: contact resting on the pad copper
    if a.case == "vendor":
        HB = 1.57
        sub = CSX.AddMaterial("fr4", epsilon=a.er, kappa=2 * math.pi * 5.8e9 * EPS0 * a.er * TAND)
        sub.AddBox([0, -10, -HB], [X1, 10, 0], priority=1)
        pec.AddBox([0, -10, -HB], [X1, 10, -HB], priority=20)                      # bottom ground (sheet)
        zbot = -HB
        zl = [-HB, 0]
        line_w = LINE_A
        zref, vias, extra_x, extra_y = zbot, [], [], []
    elif a.case == "board":
        # copper imported from the saved board up to x = XCUT; beyond it the line continues as the synthetic GCPW over L2
        z2, z3, z4 = -0.2104, -0.2104 - 0.0152 - 1.065, -0.2104 - 0.0152 - 1.065 - 0.0152 - 0.2104
        sub = CSX.AddMaterial("fr4", epsilon=a.er, kappa=2 * math.pi * 5.8e9 * EPS0 * a.er * TAND)
        sub.AddBox([0, -10, z4], [X1, 10, 0], priority=1)
        XCUT = a.xcut
        layers, bvias, cut, pw = board_copper(a.pcb, a.ref, XCUT, 10.0)
        print(f"board: {', '.join(f'{k} {len(v)} polygons' for k, v in layers.items())}; {len(bvias)} vias; cut-back {cut}; centre pad {pw} mm")
        for poly in layers["F.Cu"]:
            pec.AddLinPoly(np.array(poly).T, "z", 0, TCU, priority=10)
        for lay, z in (("In1.Cu", z2), ("In2.Cu", z3), ("B.Cu", z4)):
            for poly in layers[lay]: pec.AddPolygon(np.array(poly).T, "z", z, priority=20)
        zbot, zl, line_w, zref = z4, [z2, z3, z4, 0], W_GCPW, z2
        gy, xe = W_GCPW / 2 + G_GCPW, X1 - 8.0
        for z in (z2, z3, z4): pec.AddBox([XCUT, -10, z], [X1, 10, z], priority=20)
        for s in (-1, 1): pec.AddBox([XCUT, s * gy, 0], [xe, s * 10, TCU], priority=10)
        vias = [(x, y, d) for x, y, d in bvias] + [(x, s * (gy + 0.45), 0.3) for s in (-1, 1) for x in np.arange(XCUT + 0.75, xe - 1.0, 1.5)]
        for (vx, vy, d) in vias:
            pec.AddBox([vx - d / 2, vy - d / 2, z4], [vx + d / 2, vy + d / 2, TCU], priority=10)
        extra_x = [XCUT] + ([cut[0], cut[1]] if cut else []) + [v[0] + s * v[2] / 2 for v in vias for s in (-1, 1)]
        extra_y = [s * v for s in (-1, 1) for v in (gy, W_GCPW / 2 - fine / 3, W_GCPW / 2 + 2 * fine / 3, pw / 2 + G_GCPW)]
        extra_y += ([cut[2], cut[3]] if cut else []) + [v[1] + s * v[2] / 2 for v in vias for s in (-1, 1)]
    else:
        # JLC04161H-7628, ground planes as PEC sheets; L3 modelled as ground (power plane or the planned GND fill: AC ground either way)
        z2, z3, z4 = -0.2104, -0.2104 - 0.0152 - 1.065, -0.2104 - 0.0152 - 1.065 - 0.0152 - 0.2104
        sub = CSX.AddMaterial("fr4", epsilon=a.er, kappa=2 * math.pi * 5.8e9 * EPS0 * a.er * TAND)
        sub.AddBox([0, -10, z4], [X1, 10, 0], priority=1)
        sb = a.setback                                                             # plane setback from the board edge (zones end 0.30-0.35 mm in)
        pec.AddBox([sb, -10, z4], [X1, 10, z4], priority=20)                       # L4 solid
        for s in (-1, 1): pec.AddBox([0, s * GND_C / 2, z4], [PAD_E, s * GND_D / 2, z4], priority=20)   # bottom ground pads to the edge
        for z in (z2, z3):                                                         # L2, L3 with the cut-back (x < xcb, |y| < ycb)
            pec.AddBox([max(a.xcb, sb), -10, z], [X1, 10, z], priority=20)
            for s in (-1, 1):
                if a.xcb > sb: pec.AddBox([sb, s * a.ycb, z], [a.xcb, s * 10, z], priority=20)
        zbot, zl, line_w, zref = z4, [z2, z3, z4, 0], W_GCPW, z2
        # L1 ground: from the pad end on, the pour edge follows the line (taper, then GCPW) at the GCPW gap; joins the ground pads.
        # Stitching vias (0.3 mm drill, modelled as 0.3 mm square PEC posts through all layers).
        xg, gy, xe = PAD_E + max(a.taper, G_GCPW), W_GCPW / 2 + G_GCPW, X1 - 8.0
        vias = []
        for s in (-1, 1):
            g0 = pw / 2 + G_GCPW                                                # pour edge beside the pad end; never touches the pad end
            px = [PAD_E, PAD_E + G_GCPW, PAD_E + G_GCPW, xe, xe, PAD_E] if a.taper < G_GCPW else [PAD_E, xg, xe, xe, PAD_E]
            py = [g0, g0, gy, gy, 10, 10] if a.taper < G_GCPW else [g0, gy, gy, 10, 10]
            pec.AddLinPoly(np.array([px, s * np.array(py)]), "z", 0, TCU, priority=9)
            vx = a.xcb + 0.45                                                      # row behind the cut-back edge, clear of the pour edge
            edge = gy if vx >= xg else pw / 2 + G_GCPW + (gy - pw / 2 - G_GCPW) * (vx - PAD_E) / max(a.taper, 1e-9)
            if a.pour is not None:                                                 # L1 pour beside the pad at gap a.pour (board as routed)
                pec.AddBox([sb, s * (pw / 2 + a.pour), 0], [PAD_E + G_GCPW, s * GND_C / 2, TCU], priority=9)
            if a.padvias:                                                          # via row along the inner edge of the ground pads
                vias += [(x, s * (GND_C / 2 + 0.4)) for x in np.arange(0.75, PAD_E - 0.3, 0.75)]
            if not a.norow and a.xcb > 0: vias += [(vx, s * y) for y in np.arange(max(edge, gy) + 0.45, GND_D / 2, 0.9)]
            vias += [(x, s * (gy + 0.45)) for x in np.arange(max(xg, a.xcb + 0.45) + 1.2, xe - 1.0, 1.5)]   # GCPW fence
            if not a.padvias: vias += [(x, s * (GND_C + GND_D) / 4) for x in (1.2, 2.6, 4.0)]            # through the ground pads
        for (vx, vy) in vias:
            pec.AddBox([vx - 0.15, vy - 0.15, z4], [vx + 0.15, vy + 0.15, TCU], priority=10)
        extra_x = [a.xcb, xg] + [v[0] + d for v in vias for d in (-0.15, 0.15)]
        extra_y = [s * v for s in (-1, 1) for v in (a.ycb, gy, W_GCPW / 2 - fine / 3, W_GCPW / 2 + 2 * fine / 3, pw / 2 + (a.pour or 0))] + [v[1] + d for v in vias for d in (-0.15, 0.15)]
    ptfe = CSX.AddMaterial("ptfe", epsilon=ER_PTFE)
    # connector body: flange + a cylinder behind it, PTFE bore and inner conductor; the coax port re-draws the line from X0
    pec.AddBox([-FL_T, -FL_W / 2, zc - FL_H / 2], [0, FL_W / 2, zc + FL_H / 2], priority=5)
    pec.AddCylinder([X0, 0, zc], [-FL_T, 0, zc], FL_H / 2, priority=5)
    ptfe.AddCylinder([X0, 0, zc], [0, 0, zc], R_O, priority=6)
    pec.AddCylinder([X0, 0, zc], [a.step, 0, zc], R_I, priority=7)                  # 1.27 mm conductor up to the step (ASSUMED position)
    # contact on the pad, with a solder fillet strip so the staircase pin touches the pad
    pec.AddCylinder([a.step, 0, zc], [PIN_L, 0, zc], PIN_R, priority=7)
    pec.AddBox([0, -0.25, TCU], [PIN_L, 0.25, zc], priority=7)
    # legs on the ground pads, top and bottom, joined to the flange
    yl = (GND_C + GND_D) / 4                                                       # leg centre = ground pad centre (4.38 mm)
    yl = min(yl, FL_W / 2 - LEG_W / 2)                                             # but within the flange width
    for s in (-1, 1):
        pec.AddBox([0, s * yl - LEG_W / 2, TCU], [PIN_L, s * yl + LEG_W / 2, TCU + LEG_T], priority=7)
        pec.AddBox([0, s * yl - LEG_W / 2, zbot - LEG_T], [PIN_L, s * yl + LEG_W / 2, zbot], priority=7)
    # top copper: centre pad, line, ground pads with neck and via (board: imported; only the synthetic line beyond XCUT is added here)
    cu = pec
    xport = X1 - 8.0
    xv = PAD_E + VIA_DX
    if a.case == "board":
        cu.AddBox([a.xcut, -line_w / 2, 0], [xport, line_w / 2, TCU], priority=10)
    else:
        cu.AddBox([0, -pw / 2, 0], [PAD_E, pw / 2, TCU], priority=10)
    x_line = PAD_E
    if a.case == "ours" and a.taper > 0:                                           # linear taper pw -> W_GCPW
        cu.AddLinPoly(np.array([[PAD_E, PAD_E + a.taper, PAD_E + a.taper, PAD_E],
                                [-pw / 2, -line_w / 2, line_w / 2, pw / 2]]), "z", 0, TCU, priority=10)
        x_line = PAD_E + a.taper
    if a.case != "board": cu.AddBox([x_line, -line_w / 2, 0], [xport, line_w / 2, TCU], priority=10)   # thick copper stops at the MSL port
    for s in (-1, 1):
        if a.case == "board": break
        cu.AddBox([0, s * GND_C / 2, 0], [PAD_E, s * GND_D / 2, TCU], priority=10)
        if a.case == "ours": continue                                              # ours: pour + via rows instead of the vendor neck/via
        cu.AddBox([PAD_E, s * VIA_Y - NECK / 2, 0], [xv, s * VIA_Y + NECK / 2, TCU], priority=10)
        cu.AddBox([xv - VIA_PAD / 2, s * VIA_Y - VIA_PAD / 2, 0], [xv + VIA_PAD / 2, s * VIA_Y + VIA_PAD / 2, TCU], priority=10)
        cu.AddBox([xv - VIA_D / 2, s * VIA_Y - VIA_D / 2, zbot], [xv + VIA_D / 2, s * VIA_Y + VIA_D / 2, 0], priority=10)
    # mesh
    mx = [X0, X1, -FL_T, 0, a.step, a.setback, PIN_L, PAD_E, xv - VIA_D / 2, xv + VIA_D / 2, xport] + extra_x
    fx = list(np.arange(-1.0, max(PAD_E, a.xcb, PAD_E + a.taper) + 1.5, fine))
    my = [-Y, Y] + [s * v for s in (-1, 1) for v in (pw / 2, line_w / 2, GND_C / 2, GND_D / 2, R_O, FL_W / 2,
                                                      yl - LEG_W / 2, yl + LEG_W / 2, VIA_Y - VIA_D / 2, VIA_Y + VIA_D / 2)]
    my += extra_y
    fy = list(np.arange(-R_O - 0.2, R_O + 0.2, fine))
    mz = [ZB, ZT, TCU, zc, zc + PIN_R, zc - FL_H / 2, zc + FL_H / 2, zbot - LEG_T, TCU + LEG_T] + zl
    fz = list(np.arange(zc - R_O - 0.2, zc + R_O + 0.2, fine)) + list(np.linspace(zbot, 0, 9))
    mesh.AddLine("x", merged(mx, fx, tol_f=fine / 2)); mesh.AddLine("y", merged(my, fy, tol_f=fine / 2))
    mesh.AddLine("z", merged(mz, fz, tol_f=fine / 3))
    mesh.SmoothMeshLines("x", 0.3, 1.3); mesh.SmoothMeshLines("y", 0.3, 1.3); mesh.SmoothMeshLines("z", 0.3, 1.3)
    nx, ny, nz = (len(mesh.GetLines(d)) for d in "xyz")
    print(f"mesh {nx} x {ny} x {nz} = {nx * ny * nz / 1e6:.2f} M cells; coax R_O {R_O:.3f} mm")
    for d in "xyz":
        l = np.array(mesh.GetLines(d)); k = np.argmin(np.diff(l)); print(f"  smallest {d} cell {np.diff(l)[k]:.4f} mm at {l[k]:.3f}")
    ports = [FDTD.AddCoaxialPort(1, pec, ptfe, [X0, 0, zc], [-FL_T - 0.5, 0, zc], "x", R_I, R_O, R_O + 0.3,
                                 excite=1, FeedShift=3.0, MeasPlaneShift=5.0, priority=8),
             FDTD.AddMSLPort(2, pec, [X1, -line_w / 2, 0], [xport, line_w / 2, zref], "x", "z", MeasPlaneShift=4.0, priority=10)]
    return FDTD, ports

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("case", choices=("vendor", "ours", "board")); ap.add_argument("--er", type=float, default=None, help="default 4.3 vendor, 4.4 ours")
    ap.add_argument("--xcb", type=float, default=PAD_E, help="ours: L2/L3 cut-back length from the board edge")
    ap.add_argument("--ycb", type=float, default=GND_C / 2, help="ours: cut-back half width")
    ap.add_argument("--taper", type=float, default=0.0, help="ours: taper length from the pad end to the 0.32 mm line")
    ap.add_argument("--fine", type=float, default=0.05); ap.add_argument("--out", default="/tmp/radar_ems")
    ap.add_argument("--padw", type=float, default=PAD_B, help="ours: centre pad width (vendor 2.29 mm; current footprint 0.90 mm)")
    ap.add_argument("--pour", type=float, default=None, help="ours: L1 GND pour beside the pad at this gap (board as routed: 0.25)")
    ap.add_argument("--padvias", action="store_true", help="ours: via row (0.75 mm pitch) along the inner edge of the ground pads")
    ap.add_argument("--setback", type=float, default=0.3, help="ours: L1 pour and L2-L4 setback from the board edge")
    ap.add_argument("--step", type=float, default=0.0, help="x of the 1.27 -> 0.76 mm inner-conductor step (0 = flange face; ASSUMED)")
    ap.add_argument("--norow", action="store_true", help="ours: no via row behind the cut-back edge")
    ap.add_argument("--pcb", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "hw", "radar_lo", "radar_lo.kicad_pcb"))
    ap.add_argument("--ref", default="J35", help="board: edge-launch reference"); ap.add_argument("--xcut", type=float, default=7.5, help="board: import window depth")
    ap.add_argument("--nts", type=int, default=200000, help="timestep cap (the end criterion, -50 dB, normally stops the run)")
    ap.add_argument("--tag", default="", help="suffix for the result file")
    ap.add_argument("--check", action="store_true", help="set up only, dump the PEC edges and check the centre conductor for shorts")
    ap.add_argument("--dry", action="store_true", help="build and print the mesh only")
    a = ap.parse_args()
    if a.er is None: a.er = 4.3 if a.case == "vendor" else 4.4
    if a.case == "board": a.setback = 0.0
    tag = f"sma_{a.case}_er{a.er:.2f}" + (f"_{a.ref}_x{a.xcut:.1f}" if a.case == "board" else "") + (f"_cb{a.xcb:.2f}x{a.ycb:.2f}_t{a.taper:.2f}" if a.case == "ours" else "") + ((f"_pw{a.padw:.2f}" + ("" if a.pour is None else f"_pour{a.pour:.2f}") + ("_padvias" if a.padvias else "")
                                                       + ("_norow" if a.norow else "")
                                                       + f"_sb{a.setback:.2f}") if a.case == "ours" else "") + (f"_step{a.step:.2f}" if a.step else "") + a.tag
    sim = os.path.join(a.out, tag); os.makedirs(sim, exist_ok=True); os.makedirs(RES, exist_ok=True)
    FDTD, ports = build(a, sim)
    if a.dry: return
    if a.check:
        FDTD.Run(sim, setup_only=True, debug_PEC=True, verbose=0); pec_check(os.path.join(sim, "PEC_dump.vtp")); return
    FDTD.Run(sim, cleanup=True, verbose=0, numThreads=os.cpu_count())
    f = np.linspace(0.5e9, 20e9, 391)
    for p in ports: p.CalcPort(sim, f, ref_impedance=50)
    s11 = ports[0].uf_ref / ports[0].uf_inc; s21 = ports[1].uf_ref / ports[0].uf_inc
    db11, db21 = 20 * np.log10(abs(s11)), 20 * np.log10(abs(s21))
    vswr = (1 + abs(s11)) / (1 - abs(s11))
    ports[1].CalcPort(sim, f, ref_impedance=None)
    k = np.argmin(abs(f - 5.8e9))
    print(f"{tag}: at 5.8 GHz S11 {db11[k]:.1f} dB (VSWR {vswr[k]:.2f}), S21 {db21[k]:.2f} dB; line Z0 {np.real(ports[1].Z_ref[k]):.1f} ohm")
    for lim in (6e9, 12e9, 18e9):
        m = f <= lim; print(f"  worst up to {lim / 1e9:.0f} GHz: S11 {db11[m].max():.1f} dB, VSWR {vswr[m].max():.2f}")
    with open(os.path.join(RES, f"{tag}.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(("f_GHz", "S11_dB", "S21_dB", "VSWR"))
        w.writerows([[f"{v:.5g}" for v in r] for r in zip(f / 1e9, db11, db21, vswr)])

if __name__ == "__main__":
    main()
