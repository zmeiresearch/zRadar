"""Generate lo_canA.drawio (LO card, shield can A, to scale, 20 px/mm; top view). A proposal for the owner's placement (2026-11-12).
Coordinates in mm, origin = top-left corner of the usable area inside the frame (assumed 24 x 24 mm for the Würth 3670257,
25.7 x 25.7 mm outside; the frame footprint is not drawn yet, so the usable area is UNVERIFIED). Part boxes = courtyard sizes from
radar_lo.kicad_pcb. Goal: short Fin return (enters at the top-right wall, next to B2's PMA3-T output) and a short loop filter
(CPout -> filter column -> V940 Vtune). U20 rotation 180: Fin/Fin* (4/5) right, OSCin (9/10) top, CE/SPI/MUXout (13-17) left,
CPout (24) bottom-right corner, Vcp (22) bottom. U22 rotation -90: RF_OUT (2) right, Vtune (1) left, VCC (3) top."""
from xml.sax.saxutils import escape
A = 24.0                                         # usable inner size (UNVERIFIED)
WALL = 0.85                                      # (25.7 - 24) / 2
# (x0, y0, x1, y1, label, kind)
BLOCKS = [
 # PLL and its neighbourhood
 (3.87, 3.87, 9.13, 9.13, "U20 LMX2491 (rot 180)", "pll"),
 (0.6, 0.6, 10.5, 3.6, "REF: C200/C201, R200-R207 (0402) at OSCin 9/10", "clk"),
 (0.6, 3.9, 3.6, 10.5, "SPI R208-R210, CE, MUXout; FB204/C205 (Vcc18)", "dig"),
 (9.4, 3.9, 12.2, 8.6, "Fin: C210, C211, R211; FB201/C202 (Vcc6)", "fin"),
 (3.9, 9.4, 8.2, 11.4, "FB205/C206 (Vcc19), FB200/C208 (Vcp)", "dec"),
 (10.8, 0.6, 12.8, 3.6, "Vcc7/8 beads, caps", "dec"),
 # loop filter column
 (4.6, 11.8, 8.6, 14.6, "C212, R213+C213, R224/R225 (LF_BOT), TP201", "lf"),
 (4.6, 14.8, 8.6, 18.2, "R214, C214, R212, TP200, R221 (DNP)", "lf"),
 (0.6, 18.4, 5.86, 23.66, "U21 HMC431 (DNP): RF out cannot reach VCO_OUT", "dnp"),
 # VCO
 (8.8, 9.0, 23.6, 23.8, "U22 V940ME03-LF (rot -90), courtyard 14.8 x 14.8", "vco"),
 (13.0, 4.0, 23.6, 8.8, "VCO_VCC: R223 4R7, C219 4u7 (0805), C220, C221", "dec"),
 # outside the can
 (25.6, 15.6, 28.6, 18.0, "C222 + U25", "rfo"),
 (29.2, 14.5, 34.0, 19.4, "J24 MM8130 VCO", "tp"),
 (25.6, 0.0, 30.4, 4.9, "J23 MM8130 Fin", "tp"),
 (31.0, 1.2, 33.8, 3.6, "U24 PAT1220", "fin"),
 (34.6, 0.4, 39.4, 4.4, "from R304 (B2)", "rfo"),
 (-7.8, 19.0, -1.6, 24.0, "U4 + bias (DNP) outside", "dnp"),
]
# (from, to, label, kind)
ARROWS = [
 ((34.6, 2.4), (33.8, 2.4), "", "fin"),
 ((31.0, 2.4), (30.4, 2.4), "", "fin"),
 ((25.6, 2.4), (13.0, 2.4), "FIN_TAP (50 ohm, along the top wall)", "fin"),
 ((13.0, 2.4), (12.2, 4.6), "", "fin"),
 ((22.6, 17.2), (25.6, 17.2), "RF out", "rf"),
 ((28.6, 17.0), (29.2, 17.0), "", "rf"),
 ((34.0, 17.0), (37.0, 17.0), "W0", "rf"),
 ((8.6, 9.2), (7.5, 11.8), "CPout", "lf"),
 ((8.6, 15.5), (9.9, 15.5), "Vtune", "lf"),
 ((-3.0, 1.8), (0.6, 1.8), "REF (LVDS)", "clk"),
 ((-3.0, 6.0), (0.6, 6.0), "SPI", "dig"),
 ((-1.6, 21.0), (4.6, 13.6), "OPA_OUT", "dnp"),
 ((22.8, -2.4), (22.8, 4.0), "+V_VCO (on L3 under the Fin line)", "dec"),
 ((6.0, -2.4), (6.0, 0.6), "+3V3 / +5V0", "dec"),
]
FILL = {"pll": "#fde68a", "clk": "#ede9fe", "dig": "#dbeafe", "fin": "#f3e8ff", "dec": "#e5e7eb", "tp": "#f3f4f6", "lf": "#dcfce7",
        "dnp": "#ffffff", "vco": "#fef3c7", "rfo": "#fff7ed"}
STROKE = {"pll": "#b45309", "clk": "#7e22ce", "dig": "#1d4ed8", "fin": "#7e22ce", "dec": "#6b7280", "tp": "#6b7280", "lf": "#15803d",
          "dnp": "#9ca3af", "vco": "#d97706", "rfo": "#d97706", "rf": "#d97706"}

def main():
    S, OX, OY = 20, 240, 190
    px = lambda v: round(v * S)
    cells = [f'<mxCell id="wall" value="" style="rounded=0;html=1;fillColor=none;strokeColor=#d97706;dashed=1;strokeWidth=3;" vertex="1" parent="1"><mxGeometry x="{OX+px(-WALL)}" y="{OY+px(-WALL)}" width="{px(A+2*WALL)}" height="{px(A+2*WALL)}" as="geometry"/></mxCell>',
             f'<mxCell id="inner" value="" style="rounded=0;html=1;fillColor=#fffbeb;strokeColor=#f59e0b;strokeWidth=1;" vertex="1" parent="1"><mxGeometry x="{OX}" y="{OY}" width="{px(A)}" height="{px(A)}" as="geometry"/></mxCell>']
    for i, (x0, y0, x1, y1, lab, k) in enumerate(BLOCKS):
        dash = "dashed=1;" if k == "dnp" else ""
        cells.append(f'<mxCell id="b{i}" value="{escape(lab)}" style="rounded=0;whiteSpace=wrap;html=1;fillColor={FILL[k]};strokeColor={STROKE[k]};{dash}fontSize=10;verticalAlign=middle;" vertex="1" parent="1"><mxGeometry x="{OX+px(x0)}" y="{OY+px(y0)}" width="{px(x1-x0)}" height="{px(y1-y0)}" as="geometry"/></mxCell>')
    for i, ((x0, y0), (x1, y1), lab, k) in enumerate(ARROWS):
        dash = "dashed=1;" if k in ("fin", "dnp") else ""
        cells.append(f'<mxCell id="a{i}" value="{escape(lab)}" style="endArrow=block;endFill=1;html=1;strokeColor={STROKE[k]};strokeWidth=2;{dash}fontSize=10;fontColor={STROKE[k]};labelBackgroundColor=#ffffff;" edge="1" parent="1"><mxGeometry relative="1" as="geometry"><mxPoint x="{OX+px(x0)}" y="{OY+px(y0)}" as="sourcePoint"/><mxPoint x="{OX+px(x1)}" y="{OY+px(y1)}" as="targetPoint"/></mxGeometry></mxCell>')
    note = ("<b>LO can A floorplan proposal (to scale, 20 px/mm, top view; 2026-11-12) - not the owner's placement</b><br>"
            "Dashed orange = Würth 3670257 frame (25.7 mm outside); pale area = 24 x 24 mm assumed usable (frame footprint not drawn yet). "
            "Boxes = courtyards from the PCB. Fin enters at the top-right wall from R304 in B2 through U24 and J23, which sit outside the can between A and B2 (probe with the lids on, SHIELD_CANS.md 3); RF leaves at the right wall to C222/U25, J24 (outside) and W0. "
            "U20 rot 180 (Fin right, OSCin top, SPI left, CPout bottom-right); U22 rot -90 (RF right, Vtune left, VCC top).")
    cells.append(f'<mxCell id="note" value="{escape(note)}" style="text;html=1;align=left;verticalAlign=top;whiteSpace=wrap;fontSize=11;" vertex="1" parent="1"><mxGeometry x="20" y="10" width="{px(A)+440}" height="120" as="geometry"/></mxCell>')
    xml = ('<mxfile host="drawio"><diagram id="loA" name="LO can A"><mxGraphModel dx="1200" dy="900" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1000" pageHeight="760" math="0" shadow="0"><root>'
           '<mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(cells) + '</root></mxGraphModel></diagram></mxfile>')
    open(__file__.replace("gen_lo_canA.py", "lo_canA.drawio"), "w").write(xml)
    print("cells:", len(cells))

if __name__ == "__main__":
    main()
