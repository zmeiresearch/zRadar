"""To-scale top-view drawing of the LO card Wilkinson W0/W2 as simulated by wilkinson_ems.py (wilk case, --mask), for the owner's layout.
Geometry duplicated from wilkinson_ems.build() (that module imports openEMS at load time); keep the two in step.
Origin = ring centre, +y towards the resistor (KiCad y grows downwards: mirror y when placing). Output: results/wilk_layout.png
Run with the openEMS venv: ~/opt/openEMS/venv/bin/python design/openems/draw_wilkinson.py 7.15"""
import math, os, sys
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon, Rectangle

RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
arm = float(sys.argv[1]) if len(sys.argv) > 1 else 7.15
W50, W70 = 0.358, 0.164                      # as in wilkinson_ems.py (feeds: plain microstrip)
PAD_W, PAD_L, PAD_PITCH = 0.54, 0.64, 1.02   # KiCad R_0402_1005Metric
BODY_L, BODY_W = 1.0, 0.5                    # 0402 body
UP, KEEP = 1.0, 1.0                          # output stub length above the pad edge; pour clearance from the arms (LO_DESIGN_INPUT §5)

R = arm / math.pi
for _ in range(30):
    R = arm / (math.pi - math.asin(PAD_PITCH / 2 / R))
d = math.asin(PAD_PITCH / 2 / R)
py = R * math.cos(d)                         # pad centre y
yt = py + PAD_L / 2 + UP                     # output line centre y after the stub
yj = -R                                      # junction

SURF, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#5f5e58", "#e4e3df"
CU, PADC, ARMC, KEEPC, RESC = "#c8823c", "#b0682a", "#e05a1c", "#2a78d6", "#3b3b3b"

def arc_poly(r, a0, a1, w, n=96):
    a = np.linspace(a0, a1, n)
    return np.array([((r + w / 2) * math.cos(t), (r + w / 2) * math.sin(t)) for t in a] +
                    [((r - w / 2) * math.cos(t), (r - w / 2) * math.sin(t)) for t in a[::-1]])

def keepout():
    """Pour/via keep-out as in the footprint (gen_lib.wilkinson_fp): disc KEEP around the arms + box KEEP around the output stubs."""
    rk, xr, ytop = R + W70 / 2 + KEEP, PAD_PITCH / 2 + W50 / 2 + KEEP, yt + W50 / 2 + KEEP
    ta = math.acos(xr / rk)
    ang = np.linspace(math.pi - ta, 2 * math.pi + ta, 65)
    return np.array([(rk * math.cos(t), rk * math.sin(t)) for t in ang] + [(xr, ytop), (-xr, ytop)])

def draw(ax, detail):
    ax.set_facecolor(SURF); ax.set_aspect("equal")
    # pour keep-out: 1 mm around the arms and the output stubs, no copper inside the ring
    ax.add_patch(Polygon(keepout(), fc="#2a78d614", ec=KEEPC, lw=1, ls="--", zorder=1))
    for a0, a1 in ((-math.pi / 2, math.pi / 2 - d), (math.pi / 2 + d, 3 * math.pi / 2)):
        ax.add_patch(Polygon(arc_poly(R, a0, a1, W70), fc=ARMC, ec="none", zorder=3))
    for s in (-1, 1):
        xc = s * PAD_PITCH / 2
        ax.add_patch(Rectangle((xc - PAD_W / 2, py - PAD_L / 2), PAD_W, PAD_L, fc=PADC, ec="none", zorder=4))
        ax.add_patch(Rectangle((xc - W50 / 2, py), W50, yt + W50 / 2 - py, fc=CU, ec="none", zorder=3))          # stub up
        xe = s * (PAD_PITCH / 2 + (5.5 if not detail else 3.0))
        ax.add_patch(Rectangle((min(xc, xe), yt - W50 / 2), abs(xe - xc), W50, fc=CU, ec="none", zorder=3))      # outwards
    ax.add_patch(Rectangle((-W50 / 2, yj - (4.0 if not detail else 1.0)), W50, (4.0 if not detail else 1.0) + W70 / 2, fc=CU, ec="none", zorder=3))
    ax.add_patch(Rectangle((-BODY_L / 2, py - BODY_W / 2), BODY_L, BODY_W, fc="none", ec=RESC, lw=1.2, ls=(0, (3, 2)), zorder=5))
    ax.grid(True, color=GRID, lw=0.6, zorder=0)
    ax.tick_params(colors=INK2, labelsize=8)
    for sp in ax.spines.values(): sp.set_visible(False)

def dim(ax, p0, p1, text, off=(0, 0), **kw):
    ax.annotate("", p1, p0, arrowprops=dict(arrowstyle="<->", color=INK, lw=0.8, shrinkA=0, shrinkB=0), zorder=6)
    m = ((p0[0] + p1[0]) / 2 + off[0], (p0[1] + p1[1]) / 2 + off[1])
    ax.text(*m, text, fontsize=8, color=INK, ha="center", va="center", zorder=7,
            bbox=dict(fc=SURF, ec="none", pad=0.6), **kw)

def note(ax, xy, xytext, text):
    ax.annotate(text, xy, xytext, fontsize=8, color=INK, ha="left", va="center", zorder=7,
                arrowprops=dict(arrowstyle="-", color=INK2, lw=0.7))

fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 5.8), facecolor=SURF, gridspec_kw=dict(width_ratios=[1.25, 1]))
draw(a1, False)
a1.set_xlim(-7, 7)
a1.set_title("Full view (mm, origin = ring centre)", loc="left", fontsize=10, color=INK)
dim(a1, (-R, 0), (R, 0), f"⌀ {2 * R:.2f} (centreline)")
dim(a1, (-6.4, yt), (-6.4, yj), f"{yt - yj:.2f}", rotation=90)
a1.plot([-6.6, -0.2], [yj, yj], color=INK2, lw=0.5, ls=":", zorder=2)
note(a1, (R * math.cos(-0.5), R * math.sin(-0.5)), (3.6, -2.6), f"arm {arm:.2f} along centreline\njunction → pad centre\n70.7 Ω, {W70} mm")
note(a1, (0, yj - 2.5), (1.2, -5.6), f"IN, 50 Ω, {W50} mm")
note(a1, (5.0, yt), (2.6, 4.7), f"OUT 2 / OUT 3, 50 Ω, {W50} mm")
note(a1, (-(R + W70 / 2 + KEEP) * 0.707, -(R + W70 / 2 + KEEP) * 0.707), (-6.8, -5.4),
     f"pour/via keep-out {KEEP:g} mm around arms\nand stubs, nothing inside the ring")
a1.text(-6.9, -6.4, "Copper as simulated in openEMS (feeds are plain microstrip in the model;\n"
        "outside the keep-out the 50 Ω lines can change to GCPW 0.320 / 0.25 gap, not simulated)",
        fontsize=7.5, color=INK2, va="top")
a1.set_ylim(-7.4, 5.2)

draw(a2, True)
a2.set_xlim(-2.3, 2.3); a2.set_ylim(py - 1.7, yt + 1.0)
a2.set_title("Detail: resistor and output bends", loc="left", fontsize=10, color=INK)
dim(a2, (-PAD_PITCH / 2, py - 0.62), (PAD_PITCH / 2, py - 0.62), f"{PAD_PITCH} pitch")
dim(a2, (PAD_PITCH / 2 + PAD_W / 2 + 0.12, py + PAD_L / 2), (PAD_PITCH / 2 + PAD_W / 2 + 0.12, yt), f"{UP + 0.0:.2f}", off=(0.17, 0))
dim(a2, (-PAD_PITCH / 2 - PAD_W / 2, py - 0.9), (-PAD_PITCH / 2 + PAD_W / 2, py - 0.9), f"{PAD_W}", off=(0, -0.08))
dim(a2, (-1.55, py - PAD_L / 2), (-1.55, py + PAD_L / 2), f"{PAD_L}", off=(-0.17, 0))
note(a2, (0, py + BODY_W / 2), (-2.25, py - 1.45), "100 Ω 0402 thin film\n(body dashed)")
note(a2, (R * math.cos(math.pi / 2 - d - 0.25), R * math.sin(math.pi / 2 - d - 0.25)), (0.25, py - 1.4),
     f"arm ends at the pad centre,\n±{math.degrees(d):.1f}° off the top")
a2.text(-2.25, yt + 0.9, f"pad centres (±{PAD_PITCH / 2:.2f}, {py:.3f}); output line centre y = {yt:.3f}\n"
        "square bends as simulated (mitring not modelled)", fontsize=7.5, color=INK2, va="top")

fig.suptitle(f"LO card Wilkinson W0/W2 layout proposal, to scale (arm {arm:.2f} mm, ring ⌀ {2 * R:.2f} mm), L1 over L2, JLC04161H-7628",
             x=0.01, ha="left", fontsize=11, color=INK)
fig.tight_layout()
out = os.path.join(RES, "wilk_layout.png"); fig.savefig(out, dpi=150, facecolor=SURF); print(out)
print(f"R {R:.4f}, d {math.degrees(d):.3f} deg, pad y {py:.4f}, junction y {yj:.4f}, output y {yt:.4f}")
