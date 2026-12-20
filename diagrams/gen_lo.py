"""Generate lo.drawio (LO card sample floorplan, to scale, 8 px/mm; top view).
Single source of truth: BLOCKS (mm, origin = top-left corner of radar_lo.kicad_pcb's outline, which sits at (40, 40) in the board file;
y grows downwards as in KiCad). Fixed by the board: J1 (RMI header, bottom side), TX OUT J35, the four M3 holes. Everything else is a
proposal for the owner's placement (2026-11-07), following LO_DESIGN_INPUT.md §5 and SHIELD_CANS.md §2."""
from xml.sax.saxutils import escape
W, H = 95, 65
P1 = 8.37                                        # J1 pin 1 y; pin n sits in row (n - 1) // 2, 2.54 mm pitch
row = lambda pin: P1 + (pin - 1) // 2 * 2.54
# (x0, y0, x1, y1, label, kind)
BLOCKS = [
 (5.7, 6.0, 11.9, 58.0, "J1 RMI (bottom)", "sock"),
 (13, 1.5, 76, 19.5, "LDOs: TPS7A47 x4 (6V0 PMA3, 5V0, VCO 5.1V, 10V DNP), TPS7A94 (3V3), ferrites, bulk caps, TPs. "
                     "Fed from pins 1-4 (6V5/12V); VCO and 3V3 outputs at the right/lower end, toward A", "pwr"),
 (13, 20.5, 30, 35.5, "Interlock gates U15-U17, EEPROM, I2C/GPIO pull-ups, LEDs D1/D2 (visible from above)", "dig"),
 (12.6, 37, 17.4, 58, "J20/J21 U.FL", "clk"),
 (18.5, 37, 43.5, 62, "Can A 25 x 25: LMX2491, loop filter, V940ME03-LF 12.7 x 12.7 (HMC431 DNP), VCO RC filter, 3 dB pad. "
                      "OPA210 option (DNP) outside at the top wall, its output through R221/C214 inside", "rfA"),
 (44.5, 40, 49.5, 47, "W0", "rf"),
 (50, 21, 79.4, 39.5, "Can B2 29.4 x 18.5 (Tx arm): PMA3-T, tap R304, 6 dB trim, HSWA2, LFCN-6000+ (BFCN DNP)", "rfB"),
 (50, 43, 79.4, 61.5, "Can B1 29.4 x 18.5 (LO arm): PMA3-L, W2", "rfB"),
 (88.9, 26.4, 95, 38.7, "J35 TX OUT edge SMA", "sma"),
 (80.3, 42, 88.7, 50.4, "J37 LO1 SMA", "sma"),
 (80.3, 51, 88.7, 59.4, "J38 LO2 SMA", "sma"),
 (39, 34.5, 44, 39.5, "J23 Fin", "tp"),
 (44.5, 47.5, 49.5, 52.5, "J24 VCO", "tp"),
 (51, 33.5, 56, 38.5, "J30", "tp"),
 (59, 44, 64, 49, "J33", "tp"),
]
PINS = [((1, 4), "6V5/12V"), ((9, 14), "SPI"), ((15, 24), "GPIO, I2C, PGOOD"), ((27, 28), "REF"), ((31, 40), "IF/AUX unused")]
# (from (x, y), to (x, y), label, kind) in mm
ARROWS = [
 ((12, row(27) + 1.3), (18.5, row(27) + 1.3), "", "clk"),
 ((43.5, 45), (44.5, 45), "", "rf"),
 ((47, 40), (52, 39.5), "", "rf"),
 ((49.5, 46), (52, 47), "", "rf"),
 ((79.4, 32.5), (88.9, 32.5), "TX", "rf"),
 ((79.4, 46.2), (80.3, 46.2), "", "rf"),
 ((79.4, 55.2), (80.3, 55.2), "", "rf"),
 ((55, 39.5), (41.5, 39.5), "Fin (tap)", "fin"),
]
HOLES = [(3.5, 3.5), (3.5, 61.5), (91.5, 3.5), (91.5, 61.5)]
FILL = {"sock": "#e5e7eb", "pwr": "#fee2e2", "dig": "#dbeafe", "clk": "#ede9fe", "rfA": "#fef3c7", "rfB": "#fef3c7", "rf": "#fde68a",
        "sma": "#ffffff", "tp": "#f3f4f6"}
STROKE = {"sock": "#333333", "pwr": "#dc2626", "dig": "#1d4ed8", "clk": "#7e22ce", "rfA": "#d97706", "rfB": "#d97706", "rf": "#d97706",
          "sma": "#111111", "tp": "#6b7280", "fin": "#7e22ce"}
def main():
    S, OX, OY = 8, 40, 110
    px = lambda v: round(v * S)
    cells = [f'<mxCell id="board" value="" style="rounded=0;whiteSpace=wrap;html=1;fillColor=#f8fafc;strokeColor=#111111;strokeWidth=3;" vertex="1" parent="1"><mxGeometry x="{OX}" y="{OY}" width="{px(W)}" height="{px(H)}" as="geometry"/></mxCell>']
    for i, (x0, y0, x1, y1, lab, k) in enumerate(BLOCKS):
        dash = "dashed=1;strokeWidth=2;" if k in ("rfA", "rfB") else ""
        fs = 9 if k == "tp" else 11
        cells.append(f'<mxCell id="b{i}" value="{escape(lab)}" style="rounded=0;whiteSpace=wrap;html=1;fillColor={FILL[k]};strokeColor={STROKE[k]};{dash}fontSize={fs};verticalAlign=middle;" vertex="1" parent="1"><mxGeometry x="{OX+px(x0)}" y="{OY+px(y0)}" width="{px(x1-x0)}" height="{px(y1-y0)}" as="geometry"/></mxCell>')
    for i, ((a, b), lab) in enumerate(PINS):
        y0, y1 = row(a) - 1.0, row(b) + 1.0
        cells.append(f'<mxCell id="p{i}" value="{escape(f"{a}-{b} {lab}")}" style="text;html=1;align=right;verticalAlign=middle;fontSize=9;fontColor=#374151;" vertex="1" parent="1"><mxGeometry x="{OX-150}" y="{OY+px(y0)}" width="145" height="{px(y1-y0)}" as="geometry"/></mxCell>')
        cells.append(f'<mxCell id="pb{i}" value="" style="rounded=0;html=1;fillColor=#9ca3af;strokeColor=none;" vertex="1" parent="1"><mxGeometry x="{OX+px(5.7)}" y="{OY+px(y0)}" width="{px(1.2)}" height="{px(y1-y0)}" as="geometry"/></mxCell>')
    for i, ((x0, y0), (x1, y1), lab, k) in enumerate(ARROWS):
        dash = "dashed=1;" if k == "fin" else ""
        cells.append(f'<mxCell id="a{i}" value="{escape(lab)}" style="endArrow=block;endFill=1;html=1;strokeColor={STROKE[k]};strokeWidth=2;{dash}fontSize=10;fontColor={STROKE[k]};labelBackgroundColor=#ffffff;" edge="1" parent="1"><mxGeometry relative="1" as="geometry"><mxPoint x="{OX+px(x0)}" y="{OY+px(y0)}" as="sourcePoint"/><mxPoint x="{OX+px(x1)}" y="{OY+px(y1)}" as="targetPoint"/></mxGeometry></mxCell>')
    for i, (x, y) in enumerate(HOLES):
        cells.append(f'<mxCell id="h{i}" value="" style="ellipse;whiteSpace=wrap;html=1;fillColor=#9ca3af;strokeColor=#374151;" vertex="1" parent="1"><mxGeometry x="{OX+px(x-3.5)}" y="{OY+px(y-3.5)}" width="{px(7)}" height="{px(7)}" as="geometry"/></mxCell>')
    note = ("<b>LO card sample floorplan: 95 x 65 mm, 4-layer FR4, top view (to scale, 8 px/mm; LO rev 0.3.6) - a proposal, not the owner's placement</b><br>"
            "Fixed: J1 (RMI, bottom side, left short edge; pin groups at the left), J35 TX OUT (right edge), M3 holes (grey). Dashed orange = shield-can frames "
            "(SHIELD_CANS.md: A 25 x 25, B1/B2 29.4 x 18.5). MM8130s (small grey): J23 Fin and J24 VCO in the wall gaps of A, J30/J33 inside B2/B1 right after the PMA3s (probe with the lid off); SMAs outside the cans.<br>"
            "Flow: REF (pins 27/28) -> A -> W0 -> B2 (Tx, tap back to Fin in A) and B1 (LO, W2 -> LO1/LO2). Power top, logic top-left next to the GPIO pins.")
    cells.append(f'<mxCell id="note" value="{escape(note)}" style="text;html=1;align=left;verticalAlign=top;whiteSpace=wrap;fontSize=11;" vertex="1" parent="1"><mxGeometry x="{OX-150}" y="10" width="{px(W)+150}" height="90" as="geometry"/></mxCell>')
    xml = ('<mxfile host="drawio"><diagram id="lo" name="LO floorplan"><mxGraphModel dx="1200" dy="900" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1100" pageHeight="700" math="0" shadow="0"><root>'
           '<mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(cells) + '</root></mxGraphModel></diagram></mxfile>')
    open(__file__.replace("gen_lo.py", "lo.drawio"), "w").write(xml)
    print("cells:", len(cells))


if __name__ == "__main__":
    main()
