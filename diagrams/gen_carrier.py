"""Generate carrier.drawio (to-scale floorplan, 5 px/mm).
Single source of truth: BLOCKS (mm, origin = top-left of the carrier; y grows toward the digital strip)."""
from xml.sax.saxutils import escape
W, H = 220, 100
# (x0, y0, x1, y1, drawio label, ascii label, kind); positions from the owner's placement in radar_carrier.kicad_pcb (2026-10-24),
# moved up 80 mm with the board in rev 0.4.33 (2026-11-03); the cards overhang the top edge, only their 15 mm header end is drawn
BLOCKS = [
 (2.5, 0, 67.5, 15, "RF1 card (J1) 95 x 65 - header end only (overhangs 80 mm), GND pour beneath", "RF1 card  J1", "card"),
 (77.5, 0, 142.5, 15, "RF2 card (J2) 95 x 65", "RF2 card  J2", "card"),
 (152.5, 0, 217.5, 15, "LO card (J3) 95 x 65", "LO card  J3", "card"),
 (9.1, 4.5, 60.9, 10.5, "J1 socket 2x20", "J1 socket", "sock"),
 (84.1, 4.5, 135.9, 10.5, "J2 socket 2x20", "J2 socket", "sock"),
 (159.1, 4.5, 210.9, 10.5, "J3 socket 2x20", "J3 socket", "sock"),
 (6, 15, 214, 25, "6V5 / 12V distribution (L3 pour) + ferrite and 10 uF at each socket", "6V5/12V bus + ferrite/10uF per slot", "pwr"),
 (35, 18.5, 104, 27, "IF corridor: J1/J2 IF pairs to the AFE, guarded, short", "IF corridor (J1/J2 pairs -> AFE)", "ana"),
 (52, 28, 59, 35, "U.FL TEST8", "TEST8", "ana"),
 (78, 28, 85, 35, "U.FL TEST1", "TEST1", "ana"),
 (56, 37, 82, 56, "AFE5801 (QFN-64 9x9) + decoupling, between J1 and J2; IN pins face the sockets, LVDS toward the i9", "AFE5801", "ana"),
 (186, 17, 211, 39, "XO 100 MHz + AD9508 + REF OUT P/N U.FL (below J3, right edge)", "XO + AD9508", "clk"),
 (186, 52, 220, 76, "USB-C (right edge) + FT2232H + EEPROM", "USB", "dig"),
 (110.5, 23.7, 146, 91.3, "Colorlight i9 module (67.6 x 35.5) - along y, no parts beneath", "Colorlight i9 module", "dig"),
 (140, 21, 152, 94, "SODIMM-200 socket TE 1473149-4", "SODIMM", "dig"),
 (111, 73.9, 114, 81.5, "J62 pogo", "J62", "dig"),
 (159.3, 79.5, 179.2, 100, "RJ45 J20 (PHY1)", "RJ45 J20", "dig"),
 (184.3, 79.5, 204.2, 100, "RJ45 J21 (PHY2, DNP)", "RJ45 J21", "dig"),
 (0, 55, 12, 88, "12 V barrel + screw terminal", "12V in", "pwr"),
 (8, 41, 24, 52, "BUCK_6V5 LM53603 + L", "6V5 buck", "pwr"),
 (14, 78, 26, 87, "eFuse TPS25921", "eFuse", "pwr"),
 (15, 61, 47, 73, "LDOs: MCP1703 x2, TPS7A94 x3 (placement in progress)", "LDOs", "pwr"),
 (29, 77, 94, 96, "TPS62913 x3 (5V0, 3V8, 2V4) + LC", "3x TPS62913", "pwr"),
]
HOLES = [(x0 + dx, 11.5) for x0 in (2.5, 77.5, 152.5) for dx in (3.5, 61.5)] + [(4, 4), (216, 4), (4, 96), (96, 96), (216, 96)]
FILL = {"card": "#ffffff", "sock": "#e5e7eb", "rf": "#fef3c7", "pwr": "#fee2e2", "ana": "#dcfce7", "clk": "#ede9fe", "dig": "#dbeafe"}
STROKE = {"card": "#999999", "sock": "#333333", "rf": "#d97706", "pwr": "#dc2626", "ana": "#15803d", "clk": "#7e22ce", "dig": "#1d4ed8"}
def main():
    S, OX, OY = 5, 40, 80
    cells = []
    def px(v): return round(v * S)
    cells.append(f'<mxCell id="board" value="" style="rounded=0;whiteSpace=wrap;html=1;fillColor=#f8fafc;strokeColor=#111111;strokeWidth=3;" vertex="1" parent="1"><mxGeometry x="{OX}" y="{OY}" width="{px(W)}" height="{px(H)}" as="geometry"/></mxCell>')
    for i, (x0, y0, x1, y1, lab, _, k) in enumerate(BLOCKS):
        dash = "dashed=1;" if k == "card" else ""
        va = "top" if k == "card" else "middle"
        cells.append(f'<mxCell id="b{i}" value="{escape(lab)}" style="rounded=0;whiteSpace=wrap;html=1;fillColor={FILL[k]};strokeColor={STROKE[k]};{dash}fontSize=10;verticalAlign={va};opacity={"60" if k=="card" else "100"};" vertex="1" parent="1"><mxGeometry x="{OX+px(x0)}" y="{OY+px(y0)}" width="{px(x1-x0)}" height="{px(y1-y0)}" as="geometry"/></mxCell>')
    for i, (x, y) in enumerate(HOLES):
        cells.append(f'<mxCell id="h{i}" value="" style="ellipse;whiteSpace=wrap;html=1;fillColor=#9ca3af;strokeColor=#374151;" vertex="1" parent="1"><mxGeometry x="{OX+px(x)-8}" y="{OY+px(y)-8}" width="16" height="16" as="geometry"/></mxCell>')
    note = ("<b>Digitiser carrier floorplan: 220 x 100 mm, 4-layer FR4 (to scale, 5 px/mm; rev 0.4.33)</b><br>Cards overhang the top edge by 80 mm (only the header end is drawn); their far holes go to the baseplate. Grey dots: M3 holes "
            "(near card holes: 11 mm standoffs stacked on baseplate standoffs through the carrier; 5 carrier-only holes).<br>"
            "Zones: slots (GND pour, no parts beneath) | power (left) | AFE between J1 and J2 | i9 along y right of centre | clocks and USB on the right edge | RJ45 bottom right.")
    cells.append(f'<mxCell id="note" value="{escape(note)}" style="text;html=1;align=left;verticalAlign=top;whiteSpace=wrap;fontSize=11;" vertex="1" parent="1"><mxGeometry x="{OX}" y="10" width="{px(W)}" height="60" as="geometry"/></mxCell>')
    xml = ('<mxfile host="drawio"><diagram id="carrier" name="Carrier floorplan"><mxGraphModel dx="1200" dy="900" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1250" pageHeight="1000" math="0" shadow="0"><root>'
           '<mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(cells) + '</root></mxGraphModel></diagram></mxfile>')
    open(__file__.replace("gen_carrier.py", "carrier.drawio"), "w").write(xml)

    print("cells:", len(cells))


if __name__ == "__main__":
    main()
