"""Plot the openEMS Wilkinson S-parameters (results/wilk_mask_arm<L>_p1.csv and _p2.csv) as two panels:
transmission (S21, S31) and match/isolation (S11, S22, S32). Band 5.725-5.875 GHz shaded.
Run with the openEMS venv: ~/opt/openEMS/venv/bin/python design/openems/plot_wilkinson.py 7.15"""
import csv, os, sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "results")
arm = sys.argv[1] if len(sys.argv) > 1 else "7.15"
SURF, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#5f5e58", "#e4e3df"
COL = {"S11": "#2a78d6", "S21": "#eb6834", "S31": "#1baf7a", "S22": "#eda100", "S32": "#e87ba4"}   # fixed per entity
LABEL_AT = {"S11": 4.0, "S22": 3.9, "S32": 7.6}
NAME = {"S11": "S11 input match", "S21": "S21 to out 2", "S31": "S31 to out 3", "S22": "S22 output match", "S32": "S32 isolation"}

def load(tag):
    with open(os.path.join(RES, f"wilk_mask_arm{arm}_{tag}.csv")) as fh:
        r = list(csv.reader(fh)); hdr = r[0]
        cols = list(zip(*[[float(v) for v in row] for row in r[1:]]))
        return {h.replace("_dB", "").replace("_GHz", ""): c for h, c in zip(hdr, cols)}

d1, d2 = load("p1"), load("p2")
f = d1["f"]
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), facecolor=SURF)
panels = [(axes[0], [("S21", d1), ("S31", d1)], (-4.5, -2.5), "Transmission (dB)"),
          (axes[1], [("S11", d1), ("S22", d2), ("S32", d2)], (-45, 0), "Match and isolation (dB)")]
for ax, series, ylim, title in panels:
    ax.set_facecolor(SURF)
    ax.axvspan(5.725, 5.875, color="#ececea", zorder=0, lw=0)
    for k, d in series:
        ax.plot(f, d[k], color=COL[k], lw=2, zorder=3)
        if k in LABEL_AT:                   # direct labels where the curves are apart; S21/S31 lie on top of each other (legend only)
            i = min(range(len(f)), key=lambda j: abs(f[j] - LABEL_AT[k]))
            ax.annotate(NAME[k], (f[i], d[k][i]), xytext=(0, 7), textcoords="offset points", fontsize=9, color=INK, ha="center")
    ax.set_xlim(f[0], f[-1]); ax.set_ylim(*ylim)
    ax.set_title(title, loc="left", fontsize=11, color=INK)
    ax.set_xlabel("Frequency (GHz)", color=INK2, fontsize=9)
    ax.grid(True, color=GRID, lw=0.8); ax.tick_params(colors=INK2, labelsize=9)
    for s in ax.spines.values(): s.set_visible(False)
    ax.text(5.8, ylim[1] - (ylim[1] - ylim[0]) * 0.04, "5.725-5.875", ha="center", va="top", fontsize=8, color=INK2)
    ax.legend([plt.Line2D([], [], color=COL[k], lw=2) for k, _ in series], [NAME[k] for k, _ in series],
              loc="lower left", fontsize=8, frameon=False, labelcolor=INK)
band = [i for i, x in enumerate(f) if 5.725 <= x <= 5.875]
worst = lambda d, k, fn: fn(d[k][i] for i in band)
summary = (f"5.725-5.875 GHz (worst case)\n"
           f"S21 / S31  {worst(d1, 'S21', min):.2f} / {worst(d1, 'S31', min):.2f} dB\n"
           f"imbalance  {max(abs(d1['S21'][i] - d1['S31'][i]) for i in band):.3f} dB\n"
           f"S11  {worst(d1, 'S11', max):.1f} dB,  S22  {worst(d2, 'S22', max):.1f} dB\n"
           f"S32  {worst(d2, 'S32', max):.1f} dB")
axes[0].text(8.9, -2.62, summary, ha="right", va="top", multialignment="left", fontsize=8.5, color=INK, family="monospace",
             bbox=dict(fc=SURF, ec=GRID, pad=4))
fig.suptitle(f"LO card Wilkinson (ring, arm {arm} mm, 0.164 mm arms, 100 ohm 0402), openEMS, JLC04161H-7628 with mask",
             x=0.01, ha="left", fontsize=11, color=INK)
fig.tight_layout()
out = os.path.join(RES, f"wilk_arm{arm}.png"); fig.savefig(out, dpi=130, facecolor=SURF); print(out)
