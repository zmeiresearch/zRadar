"""Generate lo_canC.drawio (LO card, test-fit of a can C = VCO + 3 dB pad + J24 + W0, to scale; top view). A proposal for the owner (2026-11-12).
Page 1 (20 px/mm): contents of a Laird BMI-S-203 (26.21 mm outside; usable 23.71 x 23.71 mm = inside the 0.75 mm foot flange and the 0.5 mm
component keep-out, as in gen_lib.laird_bmi_fp). Coordinates in mm, origin = top-left corner of the usable area. Part boxes = courtyards from
radar_lo.kicad_pcb (W0 = the full extent of radar:Wilkinson_5G8_Ring_JLC7628 incl. its 1 mm copper keep-out). The script checks that every
box lies inside the usable area and that no two boxes overlap.
Page 2 (8 px/mm): the board, with B1/B2 where the owner placed them, can C left of them and can A (PLL, BMI-S-209) below C."""
from xml.sax.saxutils import escape
A = 23.71                                        # BMI-S-203 usable area (26.21 - 2 x (0.75 + 0.5))
WALL = 1.25                                      # usable edge -> outer frame edge
# V940 (radar:ZComm_MINI-14S-L) rot 180: Vtune (pad 1) top, RF_OUT (2) bottom, VCC (3) right; origin (8.045, 9.0) -> pads below
PADS = {"Vtune": (8.93, 2.65), "RF": (7.28, 15.35), "VCC": (14.40, 10.65)}
# (x0, y0, x1, y1, label, kind)
BLOCKS = [
 (0.2, 1.6, 15.45, 16.6, "U22 V940ME03-LF (rot 180), courtyard 15.25 x 15.0", "vco"),
 # Vtune pole at the Vtune pin (top strip)
 (2.0, 0.02, 4.96, 1.48, "R214", "lf"),
 (5.1, 0.02, 8.06, 1.48, "C214", "lf"),
 (9.4, 0.02, 12.36, 1.48, "R212", "lf"),
 (12.6, 0.4, 13.6, 1.1, "TP200", "lf"),
 (16.0, 0.02, 18.96, 1.48, "R221 (DNP)", "dnp"),
 # VCO supply at the VCC pin (right column)
 (15.6, 9.2, 17.06, 12.16, "C221", "dec"),
 (17.2, 9.2, 18.66, 12.16, "C220", "dec"),
 (18.8, 8.8, 20.76, 12.2, "C219 4u7", "dec"),
 (20.9, 9.2, 22.36, 12.16, "R223 4R7", "dec"),
 # RF chain (bottom strip)
 (6.82, 16.8, 7.74, 18.62, "C222", "rfo"),
 (5.99, 18.8, 8.56, 21.89, "U25 3 dB", "rfo"),
 (8.7, 17.9, 13.5, 22.8, "J24 MM8130", "tp"),
 (13.71, 16.67, 23.71, 23.71, "W0 (NT30, rot -90) + R306; extent incl. 1 mm keep-out 10.0 x 7.04", "rf"),
]
# (from, to, label, kind)
ARROWS = [
 ((-3.0, 0.75), (2.0, 0.75), "CPOUT (L3, from A)", "lf"),
 ((10.9, 1.48), (PADS["Vtune"][0], PADS["Vtune"][1] - 0.9), "Vtune", "lf"),
 ((25.5, 10.7), (22.36, 10.7), "+V_VCO (L3)", "dec"),
 ((PADS["RF"][0], PADS["RF"][1] + 0.9), (7.28, 16.8), "", "rf"),
 ((13.5, 20.35), (13.71, 20.35), "", "rf"),
 ((23.0, 18.0), (26.5, 18.0), "W0_T -> B2", "rf"),
 ((23.0, 22.4), (26.5, 22.4), "W0_L -> B1", "rf"),
]
FILL = {"pll": "#fde68a", "clk": "#ede9fe", "dig": "#dbeafe", "fin": "#f3e8ff", "dec": "#e5e7eb", "tp": "#f3f4f6", "lf": "#dcfce7",
        "dnp": "#ffffff", "vco": "#fef3c7", "rfo": "#fff7ed", "rf": "#ffedd5", "can": "none", "fix": "#e5e7eb", "grp": "none"}
STROKE = {"pll": "#b45309", "clk": "#7e22ce", "dig": "#1d4ed8", "fin": "#7e22ce", "dec": "#6b7280", "tp": "#6b7280", "lf": "#15803d",
          "dnp": "#9ca3af", "vco": "#d97706", "rfo": "#d97706", "rf": "#d97706", "can": "#d97706", "fix": "#6b7280", "grp": "#b45309"}

# ---- page 2: board (mm, origin = board top-left; KiCad board origin at (40, 40)) ----
BMI = {"203": (26.21, 26.21), "209": (29.36, 18.50)}
def frame(key, x0, y0, rot=False):
    w, h = BMI[key]
    return (x0, y0, x0 + (h if rot else w), y0 + (w if rot else h))
B2 = (58.82, 13.00, 88.18, 31.50)               # owner's frames (centres (73.5, 22.25) and (73.5, 43.0))
B1 = (58.82, 33.75, 88.18, 52.25)
C = frame("203", 30.81, 13.00)                    # pad edge 1.0 mm from B's pads (pads 0.4 mm outside the frame)
Afr = frame("209", 16.00, 41.01)                  # pad edge 1.0 mm below C's pads
# owner's current PLL group (courtyards, board coordinates)
def cy(x, y, w, h, rot):
    if rot in (90, -90): w, h = h, w
    return (x - 40 - w / 2, y - 40 - h / 2, x - 40 + w / 2, y - 40 + h / 2)
GROUP = [cy(*p) for p in [(57.5, 75.625, 2.96, 1.46, 180), (54.75, 82.5, 1.82, .92, 0), (55.55, 79.6, 1.82, .92, 90), (56.75, 78.625, 1.82, .92, 90),
         (68.5, 84.5, 2.96, 1.46, -90), (65.5, 78.75, 2.96, 1.46, 0), (52.25, 80, 1.86, .94, 90), (65.5, 80.25, 2.96, 1.46, 0), (57.5, 74.125, 2.96, 1.46, 180),
         (57.5, 72.625, 2.96, 1.46, 180), (68.5, 87.5, 2.96, 1.46, -90), (62.5, 87, 2.96, 1.46, 180), (65.125, 86.25, 3.40, 1.96, 90), (70.75, 79.5, 1.86, .94, 90),
         (70.75, 81.75, 1.86, .94, -90), (59, 82, 5.26, 5.26, -90), (68.5, 82, 2.96, 1.46, 0), (67, 87.5, 2.96, 1.46, -90), (68.5, 80.25, 2.96, 1.46, 180)]]
G = (min(b[0] for b in GROUP), min(b[1] for b in GROUP), max(b[2] for b in GROUP), max(b[3] for b in GROUP))
BOARD = [
 (0, 0, 95, 65, "", "board"),
 (5.7, 6.0, 11.9, 58.0, "J1 RMI (bottom, THT)", "fix"),
 (11.07, 33.75, 15.43, 38.75, "J20", "fix"), (11.07, 45.25, 15.43, 50.25, "J21", "fix"),
 (12.75, 56.05, 18.25, 63.45, "U1", "fix"),
 (13.0, 3.5, 32.0, 15.7, "power parts placed so far (C1-C4, FB1, FB2)", "fix"),
 (88.9, 13.0, 95, 25.5, "J35 TX OUT", "fix"), (78.3, 53.8, 86.7, 61.7, "J37", "fix"), (66.3, 53.8, 74.7, 61.7, "J38", "fix"),
 (*B2, "B2 BMI-S-209 (placed): PMA3-T, tap R304, HSWA2, LFCN", "can"),
 (*B1, "B1 BMI-S-209 (placed): PMA3-L, W2", "can"),
 (*C, "C BMI-S-203 (proposal): V940, C222, U25 3 dB, J24, W0, VCO supply RC, Vtune pole R214/C214/R212", "canp"),
 (*Afr, "A BMI-S-209 (proposal): LMX2491, REF, loop filter up to R213/C213, decoupling", "canp"),
 (*G, "PLL group as placed now (without R212/R214/C214/R221)", "grp"),
 (17.0, 31.5, 28.0, 39.0, "J23 + U24 (Fin probe, pad), outside the cans", "tp"),
]
BOARD_ARROWS = [
 ((60.0, 27.0), (28.0, 35.0), "Fin on L3 under C (stripline, 2 via transitions)", "fin"),
 ((24.0, 39.0), (24.0, 42.0), "", "fin"),
 ((34.0, 41.5), (34.0, 38.5), "CPOUT, OPA_OUT (L3)", "lf"),
 ((56.0, 31.0), (60.0, 31.0), "W0_T", "rf"),
 ((56.0, 36.0), (60.0, 36.0), "W0_L", "rf"),
]

def check():
    bad = []
    for b in BLOCKS:
        if b[0] < -1e-6 or b[1] < -1e-6 or b[2] > A + 1e-6 or b[3] > A + 1e-6:
            bad.append(f"outside: {b[4]}")
    for i, p in enumerate(BLOCKS):
        for q in BLOCKS[i + 1:]:
            if p[0] < q[2] - 1e-6 and q[0] < p[2] - 1e-6 and p[1] < q[3] - 1e-6 and q[1] < p[3] - 1e-6:
                bad.append(f"overlap: {p[4]} / {q[4]}")
    area = sum((b[2] - b[0]) * (b[3] - b[1]) for b in BLOCKS)
    return bad, area

def cells_for(blocks, arrows, S, OX, OY, pfx):
    px = lambda v: round(v * S)
    out = []
    for i, (x0, y0, x1, y1, lab, k) in enumerate(blocks):
        if k == "board":
            st = "rounded=0;html=1;fillColor=#ffffff;strokeColor=#111827;strokeWidth=2;"
        elif k in ("can", "canp"):
            st = f"rounded=0;whiteSpace=wrap;html=1;fillColor={'#fffbeb' if k == 'can' else '#fef9c3'};strokeColor=#d97706;dashed=1;strokeWidth=3;fontSize=10;verticalAlign=top;"
        else:
            dash = "dashed=1;" if k in ("dnp", "grp") else ""
            st = f"rounded=0;whiteSpace=wrap;html=1;fillColor={FILL[k]};strokeColor={STROKE[k]};{dash}fontSize={9 if S < 10 else 10};verticalAlign={'bottom' if k == 'grp' else 'middle'};"
        out.append(f'<mxCell id="{pfx}b{i}" value="{escape(lab)}" style="{st}" vertex="1" parent="1"><mxGeometry x="{OX+px(x0)}" y="{OY+px(y0)}" width="{px(x1-x0)}" height="{px(y1-y0)}" as="geometry"/></mxCell>')
    for i, ((x0, y0), (x1, y1), lab, k) in enumerate(arrows):
        dash = "dashed=1;" if k in ("fin", "dnp", "lf", "dec") and pfx == "p2" or k == "fin" else ""
        out.append(f'<mxCell id="{pfx}a{i}" value="{escape(lab)}" style="endArrow=block;endFill=1;html=1;strokeColor={STROKE[k]};strokeWidth=2;{dash}fontSize=10;fontColor={STROKE[k]};labelBackgroundColor=#ffffff;" edge="1" parent="1"><mxGeometry relative="1" as="geometry"><mxPoint x="{OX+px(x0)}" y="{OY+px(y0)}" as="sourcePoint"/><mxPoint x="{OX+px(x1)}" y="{OY+px(y1)}" as="targetPoint"/></mxGeometry></mxCell>')
    return out

def page(pid, name, cells, w, h):
    return (f'<diagram id="{pid}" name="{name}"><mxGraphModel dx="1200" dy="900" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="{w}" pageHeight="{h}" math="0" shadow="0"><root>'
            '<mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(cells) + '</root></mxGraphModel></diagram>')

def main():
    bad, area = check()
    S, OX, OY = 20, 200, 170
    px = lambda v: round(v * S)
    c1 = [f'<mxCell id="wall" value="" style="rounded=0;html=1;fillColor=none;strokeColor=#d97706;dashed=1;strokeWidth=3;" vertex="1" parent="1"><mxGeometry x="{OX+px(-WALL)}" y="{OY+px(-WALL)}" width="{px(A+2*WALL)}" height="{px(A+2*WALL)}" as="geometry"/></mxCell>',
          f'<mxCell id="inner" value="" style="rounded=0;html=1;fillColor=#fffbeb;strokeColor=#f59e0b;strokeWidth=1;" vertex="1" parent="1"><mxGeometry x="{OX}" y="{OY}" width="{px(A)}" height="{px(A)}" as="geometry"/></mxCell>']
    c1 += cells_for(BLOCKS, ARROWS, S, OX, OY, "p1")
    note1 = ("<b>LO can C test-fit (to scale, 20 px/mm, top view; 2026-11-12) - not the owner's placement</b><br>"
             f"Dashed orange = BMI-S-203 frame (26.21 mm outside); pale area = 23.71 x 23.71 mm usable (inside the foot flange and the 0.5 mm keep-out). "
             f"Boxes = courtyards from the PCB. Courtyard fill {area:.0f} of {A*A:.0f} mm2 ({100*area/A/A:.0f} %); "
             + ("no overlaps, all inside. " if not bad else "PROBLEMS: " + "; ".join(bad) + ". ")
             + "Vertical budget: 1.48 (pole strip) + 15.0 (V940) + 7.04 (W0) = 23.52 of 23.71 mm, so about 0.1 mm spare between the strips. "
             "U21 HMC431 and R222 left out (they don't fit); J24 inside, so probe it with the lid off. W0 outputs leave through the right wall, W0_T up into B2, W0_L down into B1.")
    c1.append(f'<mxCell id="note" value="{escape(note1)}" style="text;html=1;align=left;verticalAlign=top;whiteSpace=wrap;fontSize=11;" vertex="1" parent="1"><mxGeometry x="20" y="10" width="{px(A)+420}" height="130" as="geometry"/></mxCell>')
    S2, OX2, OY2 = 8, 40, 120
    c2 = cells_for(BOARD, BOARD_ARROWS, S2, OX2, OY2, "p2")
    note2 = ("<b>LO board test-fit with a can C (to scale, 8 px/mm; 2026-11-12) - not the owner's placement</b><br>"
             "B1/B2 where the owner placed them; C (BMI-S-203) left of them, pads 1 mm apart; A (BMI-S-209, 26.86 x 16.0 mm usable) below C. "
             f"The PLL group as placed now spans {G[2]-G[0]:.1f} x {G[3]-G[1]:.1f} mm (dashed brown): it must move down by about 10 mm into A. "
             "Fin from R304 (B2) to A has no surface path (C and B1 block it): on L3 under C, or the tap moves. U1 and the power parts at the top-left of C move.")
    c2.append(f'<mxCell id="note2" value="{escape(note2)}" style="text;html=1;align=left;verticalAlign=top;whiteSpace=wrap;fontSize=11;" vertex="1" parent="1"><mxGeometry x="20" y="10" width="780" height="100" as="geometry"/></mxCell>')
    xml = ('<mxfile host="drawio">' + page("loC", "can C", c1, 1000, 900) + page("loCb", "board", c2, 900, 700) + '</mxfile>')
    open(__file__.replace("gen_lo_canC.py", "lo_canC.drawio"), "w").write(xml)
    print("fill %.0f / %.0f mm2" % (area, A * A), "problems:", bad or "none", "group", [round(v, 2) for v in G])

if __name__ == "__main__":
    main()
