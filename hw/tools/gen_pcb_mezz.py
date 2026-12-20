#!/usr/bin/env python3
"""Create the INITIAL PCB of a 95 x 65 mm RMI mezzanine (LO card now, RF card later) and its design rules.

Run with a Python that has pcbnew (KiCad's own on macOS), KiCad closed:
    "$(python3 -I hw/tools/kicad_env.py python)" hw/tools/gen_pcb_mezz.py radar_lo           # new board + rules
    "$(python3 -I hw/tools/kicad_env.py python)" hw/tools/gen_pcb_mezz.py radar_lo --rules   # rules only (board untouched)

Board (once; hand-owned from then on, the script refuses to overwrite it):
  * 4-layer JLCPCB stack-up as on the carrier (JLC04161H-7628, 1.6 mm; numbers UNVERIFIED, see gen_pcb.py),
    outline 95 x 65 mm, origin at the top-left corner, RMI header edge at x = 0 (MEZZ_INTERFACE.md 1a),
  * 4 M3 holes 3.5 mm from the corners (GND, plated, board-only footprints),
  * RMI header J1 on the BOTTOM side at the position of the carrier socket: pin 1 at (8.77, 8.37), pin 2 at
    (6.23, 8.37), pin 39 at (8.77, 56.63), taken from the routed carrier (J3 pads vs the slot standoffs H11/H12);
    the script asserts the pad positions,
  * edge-launch TX OUT (or the antenna SMA on the RF card) flush with the far short edge,
  * footprints and nets from the netlist (paths = symbol UUID paths, so F8 matches them), everything else parked
    right of the board, grouped by sheet,
  * GND zones on F.Cu, In1.Cu (solid RF reference) and B.Cu; In2.Cu is left for power / control.
Rules (also with --rules): the carrier's current board rules, severities, track and via lists (copied from
radar_carrier.kicad_pro, owner-tuned), netclasses classified from the netlist (RF_50, Diff_100, Analog_Tune, Power),
and a .kicad_dru with the carrier's generic rules plus RF-specific ones.
"""
import json, os, re, subprocess, sys
import xml.etree.ElementTree as ET
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import kicad_env
from gen_pcb import STACK                                 # same JLC stack-up as the carrier

PROJECT = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else "radar_lo"
PROJ = os.path.join(HW, PROJECT)
PCB, PRO, DRU = (os.path.join(PROJ, PROJECT + ext) for ext in (".kicad_pcb", ".kicad_pro", ".kicad_dru"))
NETLIST = os.path.join(HW, "_out", PROJECT, PROJECT + ".xml")
CARRIER_PRO = os.path.join(HW, "radar_carrier", "radar_carrier.kicad_pro")
SHARE = kicad_env.share()
MM = pcbnew.FromMM
OX, OY = 40.0, 40.0                                       # board origin on the page (aux / grid origin)
BW, BH = 95.0, 65.0
def V(x, y): return pcbnew.VECTOR2I(MM(OX + x), MM(OY + y))

# RMI header pads in card coordinates (top view), from the carrier board: J3 pad 1 (160.87, 6.23), pad 2 (160.87, 8.77),
# pad 39 (209.13, 6.23); slot standoffs H11 (156, 11.5), H12 (214, 11.5) = card holes (3.5, 3.5), (3.5, 61.5);
# card x = 15 - y_carrier, card y = x_carrier - 152.5 (a rotation, both seen from the top).
HEADER_PADS = {"1": (8.77, 8.37), "2": (6.23, 8.37), "39": (8.77, 56.63), "40": (6.23, 56.63)}
HOLES = [(3.5, 3.5), (3.5, 61.5), (91.5, 3.5), (91.5, 61.5)]
EDGE_SMA = {"radar_lo": "J35", "radar_rf": "J30"}                             # far-edge launch per card (RF card: its antenna SMA), placed by the generator
EDGE_REFS = {"radar_lo": ("J35", "J37", "J38"), "radar_rf": ("J30", "J36")}   # all edge launches (rules); LO1/LO2 J37/J38 since LO rev 0.3.14; RF: RX IN, LO IN

# netclass: (priority, track, clearance, via dia, via drill, diff width, diff gap)
# RF_50: GCPW on L1 over the solid L2, 7628 prepreg 0.21 mm, er 4.4: ~0.35 mm track with a 0.25 mm gap is an ESTIMATE
# (microstrip w/h ~1.8, the coplanar ground lowers Z); take the final width and gap from the JLC impedance calculator.
# The Wilkinson arms (70.7 ohm, ~0.2 mm) share their nets with 50 ohm lines: draw them with a custom track width.
NETCLASSES = {
    "Power":       (1, 0.4, 0.15, 0.8, 0.4, 0.0, 0.0),
    "RF_50":       (2, 0.35, 0.15, 0.6, 0.3, 0.0, 0.0),     # the 0.25 mm GCPW gap is a track rule in the .kicad_dru (pads of QFN RF pins sit 0.19-0.20 mm from GND)
    "Diff_100":    (3, 0.2, 0.15, 0.6, 0.3, 0.18, 0.15),
    "Analog_Tune": (4, 0.2, 0.15, 0.6, 0.3, 0.0, 0.0),
}
# RF pins by footprint (name substring -> pad numbers): a net touching one of them is RF_50
RF_PINS = [("Murata_MM8130", {"1", "2"}), ("RF_Attenuator_Susumu_PAT1220", {"1", "2"}), ("MCL_DQ1225", {"2", "8"}),
           ("MCL_DG983-3", {"3", "8", "13"}), ("MCL_FV1206", {"1", "3"}), ("NetTie", {"1", "2"}),
           ("Cinch_142-0701-801", {"1"}), ("SMA_Amphenol_901-144", {"1"}), ("QFN-24-1EP_4x4mm_P0.5mm_EP2.8x2.8mm", {"16"}),
           ("MCL_ROS-5776", {"10"}), ("ZComm_MINI-14S", {"2"}), ("Wilkinson_5G8", {"1", "2", "3"}), ("WQFN-24-1EP_4x4mm", {"4", "5"}),
           ("MCL_MT1818", {"2", "5", "11"}), ("MCL_DZ885", {"5", "10"})]     # RF card: JSW2 RFCOM/RF2/RF1, MCA1 RF/LO
TUNE_REFS = {"C212", "R213", "C213", "R214", "C214", "R212", "TP200", "TP201", "R215", "U23", "R216", "R217", "C216",
             "R218", "C217", "C218", "R221"}               # LO loop filter + active option
DIFF_NAMES = re.compile(r"(RMI_REF_[PN]|REF_[PN]_SEL|REF_ALT_[PN]|OSCIN_[PN])$")
POWER_NAMES = re.compile(r"^(\+\d+V\d*(_\w+)?|\d+V\d*_(OUT|RMI))$|/VDD_[TL12]$")     # LO VDD_T/L, RF card PMA3 bias VDD_1/VDD_2

def log(*a): print(*a, file=sys.stderr)

def read_netlist():
    subprocess.run([kicad_env.cli(), "sch", "export", "netlist", "--format", "kicadxml", "-o", NETLIST,
                    os.path.join(PROJ, PROJECT + ".kicad_sch")], check=True, capture_output=True)
    root = ET.parse(NETLIST).getroot()
    comps = []
    for c in root.find("components"):
        fp = c.find("footprint"); sp = c.find("sheetpath")
        props = {p.get("name"): p.get("value") for p in c.findall("property")}
        fields = {f.get("name"): (f.text or "") for f in c.find("fields")} if c.find("fields") is not None else {}
        comps.append(dict(ref=c.get("ref"), value=c.find("value").text or "", fp=fp.text if fp is not None else "",
                          path=(sp.get("tstamps") + c.find("tstamps").text), sheet=sp.get("names").strip("/") or "root",
                          props=props, fields=fields))
    nets = []
    for n in root.find("nets"):
        nm = n.get("name")
        if nm.startswith(("Net-(", "unconnected-(")): nm = nm.replace("/", "{slash}")
        nets.append((nm, [(x.get("ref"), x.get("pin"), x.get("pinfunction") or "") for x in n.findall("node")]))
    return comps, nets

def classify(comps, nets):
    fp_of = {c["ref"]: c["fp"] for c in comps}
    rf_nodes = {(c["ref"], p) for c in comps for key, pins in RF_PINS if key in c["fp"] for p in pins}
    cls = {}
    for name, nodes in nets:
        short = name.rsplit("/", 1)[-1]
        if name == "GND" or name.startswith("unconnected"): continue
        if POWER_NAMES.search(name): cls[name] = "Power"
        elif DIFF_NAMES.search(short): cls[name] = "Diff_100"
        elif any((r, p) in rf_nodes for r, p, _ in nodes): cls[name] = "RF_50"
        elif any(r in TUNE_REFS for r, p, _ in nodes) and PROJECT == "radar_lo": cls[name] = "Analog_Tune"
    return cls

def load_fp(libnick, name):
    d = os.path.join(HW, "lib", "radar.pretty") if libnick == "radar" else os.path.join(SHARE, "footprints", libnick + ".pretty")
    fp = pcbnew.FootprintLoad(d, name)
    if fp is None: raise SystemExit(f"footprint not found: {libnick}:{name}")
    return fp

def pad_xy(fp, num):
    p = [q for q in fp.Pads() if q.GetNumber() == num][0].GetPosition()
    return (round(pcbnew.ToMM(p.x) - OX, 2), round(pcbnew.ToMM(p.y) - OY, 2))

def place_header(fp):
    """Bottom side, pads exactly over the carrier socket (HEADER_PADS); tries the four rotations after the flip."""
    fp.Flip(fp.GetPosition(), pcbnew.FLIP_DIRECTION_LEFT_RIGHT)
    for rot in (0, 90, 180, 270):
        fp.SetOrientationDegrees(rot)
        x1, y1 = pad_xy(fp, "1"); tx, ty = HEADER_PADS["1"]
        fp.Move(pcbnew.VECTOR2I(MM(tx - x1), MM(ty - y1)))
        if all(abs(a - b) < 0.02 for k, want in HEADER_PADS.items() for a, b in zip(pad_xy(fp, k), want)):
            return rot
    raise SystemExit("RMI header: no rotation puts pads 1/2/39/40 on the carrier socket positions")

def place_edge_sma(fp):
    """Pads flush with the right board edge (x = BW), centred on the short edge; footprint edge side = its -y."""
    fp.SetOrientationDegrees(-90)
    b = [q for q in fp.Pads()]
    xs = [pcbnew.ToMM(q.GetBoundingBox().GetRight()) - OX for q in b]
    ys = [pcbnew.ToMM(q.GetPosition().y) - OY for q in b]
    fp.Move(pcbnew.VECTOR2I(MM(BW - max(xs)), MM(BH / 2 - (min(ys) + max(ys)) / 2)))

def build(comps, nets):
    b = pcbnew.BOARD()
    b.SetCopperLayerCount(4)
    tb = b.GetTitleBlock()
    tb.SetTitle(f"{PROJECT} (initial PCB)"); tb.SetRevision("0.1")
    tb.SetComment(1, "4-layer JLCPCB JLC04161H-7628, 1.6 mm; rules in .kicad_pro / .kicad_dru (gen_pcb_mezz.py)")
    ds = b.GetDesignSettings()
    ds.SetAuxOrigin(V(0, 0)); ds.SetGridOrigin(V(0, 0))
    ds.m_SolderMaskExpansion = MM(0.05); ds.m_SolderMaskMinWidth = MM(0.1)
    netinfo = {}
    for name, _ in nets:
        ni = pcbnew.NETINFO_ITEM(b, name); b.Add(ni); netinfo[name] = ni
    pin_net = {(r, p): (name, fn) for name, nodes in nets for r, p, fn in nodes}
    staged = []
    for c in comps:
        if not c["fp"]: log("NO FOOTPRINT:", c["ref"], c["value"]); continue
        lib, name = c["fp"].split(":", 1)
        fp = load_fp(lib, name)
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(c["ref"]); fp.SetValue(c["value"])
        fp.SetPath(pcbnew.KIID_PATH(c["path"]))
        fp.SetSheetname(c["sheet"]); fp.SetSheetfile(c["props"].get("Sheetfile", ""))
        if "dnp" in c["props"]: fp.SetDNP(True)
        fp.SetExcludedFromBOM(False)
        for k, v in c["fields"].items():
            if k != "Footprint" and v:
                try: fp.GetField(k).SetText(v) if fp.HasField(k) else fp.SetField(k, v)
                except Exception as e: log("field", c["ref"], k, e)
        for pad in fp.Pads():
            hit = pin_net.get((c["ref"], pad.GetNumber()))
            if hit: pad.SetNet(netinfo[hit[0]]); pad.SetPinFunction(hit[1])
        b.Add(fp)
        if c["ref"] == "J1": log("J1 rotation after flip:", place_header(fp))
        elif c["ref"] == EDGE_SMA.get(PROJECT): place_edge_sma(fp)
        else: staged.append((c["sheet"], c["ref"], fp))
    # park the rest right of the board, one shelf per sheet
    x0, row_w, gap = OX + BW + 15, 150.0, 2.5
    x = y = rowh = 0.0; cur = None
    for sheet, ref, fp in sorted(staged, key=lambda s: (s[0], s[1])):
        bb = fp.GetBoundingBox(True); w, h = pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())
        if sheet != cur or x + w > row_w:
            y += rowh + (6 if sheet != cur else gap); x = 0.0; rowh = 0.0; cur = sheet
        fp.Move(pcbnew.VECTOR2I(MM(x0 + x) - bb.GetLeft(), MM(OY + y) - bb.GetTop()))
        x += w + gap; rowh = max(rowh, h)
    # outline
    corners = [V(0, 0), V(BW, 0), V(BW, BH), V(0, BH)]
    for i in range(4):
        s = pcbnew.PCB_SHAPE(b); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetStart(corners[i]); s.SetEnd(corners[(i + 1) % 4])
        s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(MM(0.1)); b.Add(s)
    gnd = netinfo["GND"]
    for i, (hx, hy) in enumerate(HOLES, 1):
        h = load_fp("MountingHole", "MountingHole_3.2mm_M3_Pad")
        h.SetReference(f"H{i}"); h.SetValue("M3 standoff, GND"); h.SetPosition(V(hx, hy))
        h.SetBoardOnly(True); h.SetExcludedFromBOM(True); h.SetLocked(True)
        for p in h.Pads(): p.SetNet(gnd)
        b.Add(h)
    t = pcbnew.PCB_TEXT(b); t.SetText(f"{PROJECT.upper()} rev 0.1  JLC 4L"); t.SetPosition(V(50, 62))
    t.SetLayer(pcbnew.F_SilkS); t.SetTextSize(pcbnew.VECTOR2I(MM(1.2), MM(1.2))); t.SetTextThickness(MM(0.18)); b.Add(t)
    for layer in (pcbnew.F_Cu, pcbnew.In1_Cu, pcbnew.B_Cu):
        z = pcbnew.ZONE(b); z.SetLayer(layer); z.SetNet(gnd)
        z.SetLocalClearance(MM(0.2)); z.SetMinThickness(MM(0.15))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL); z.SetThermalReliefGap(MM(0.2)); z.SetThermalReliefSpokeWidth(MM(0.3))
        o = z.Outline(); o.NewOutline()
        for (zx, zy) in [(0.3, 0.3), (BW - 0.3, 0.3), (BW - 0.3, BH - 0.3), (0.3, BH - 0.3)]: o.Append(MM(OX + zx), MM(OY + zy))
        b.Add(z)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    pcbnew.SaveBoard(PCB, b)
    return b

def finish_board_file():
    """Stack-up block and the footprint mask-bridge permission (as the owner set on the carrier)."""
    s = open(PCB).read()
    lines = ['    (stackup', '      (layer "F.SilkS" (type "Top Silk Screen"))', '      (layer "F.Paste" (type "Top Solder Paste"))',
             '      (layer "F.Mask" (type "Top Solder Mask") (thickness 0.01))']
    for name, ty, th, mat, er in STACK:
        l = f'      (layer "{name}" (type "{ty}") (thickness {th})'
        if mat: l += f' (material "{mat}") (epsilon_r {er}) (loss_tangent 0.02)'
        lines.append(l + ')')
    lines += ['      (layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.01))', '      (layer "B.Paste" (type "Bottom Solder Paste"))',
              '      (layer "B.SilkS" (type "Bottom Silk Screen"))', '      (copper_finish "ENIG")', '      (dielectric_constraints no)', '    )']
    m = re.search(r'\n\t\(setup\n', s)
    if not m or "(stackup" in s: raise SystemExit("unexpected board file (setup / stackup)")
    s = s[:m.end()] + "\n".join(lines) + "\n" + s[m.end():]
    s = re.sub(r'\(paper "[^"]*"\)', '(paper "A3")', s)
    s, n = re.subn(r'\(allow_soldermask_bridges_in_footprints no\)', '(allow_soldermask_bridges_in_footprints yes)', s)   # switch KiCad's own entry
    if n != 1: raise SystemExit("allow_soldermask_bridges_in_footprints entry not found")
    open(PCB, "w").write(s)

def via_exempt():
    """Exposed / large ground pads where thermal or RF ground vias belong: SMD pads >= 2 mm^2 on GND, plus the
    LFCN/BFCN ground pads (datasheet: plated holes in them), on ICs, filters and the edge launch only. Read from the board
    so the list follows the footprints."""
    b = pcbnew.LoadBoard(PCB)
    out = set()
    for fp in b.GetFootprints():
        for p in fp.Pads():
            if p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD or p.GetNetname() != "GND": continue
            ref = fp.GetReference()
            if not (ref.startswith(("U", "FL")) or ref in EDGE_REFS.get(PROJECT, ())): continue     # ICs, filters, edge launch; not capacitors or U.FL
            area = pcbnew.ToMM(p.GetSize(pcbnew.F_Cu).x) * pcbnew.ToMM(p.GetSize(pcbnew.F_Cu).y) if hasattr(p, "GetSize") else 0
            if area >= 2.0 or "MCL_FV1206" in str(fp.GetFPID().GetLibItemName()):
                out.add((ref, p.GetNumber()))
    return sorted(out)

DRU_HEAD = """(version 1)
# {proj} custom rules (gen_pcb_mezz.py), JLCPCB 4-layer, carrier rules as the template.
# Netclasses (from the netlist): RF_50 GCPW on L1 (width/gap ESTIMATE until the JLC calculator), Diff_100 (REF pair,
# 0.18/0.15 as on the carrier), Analog_Tune (charge pump / Vtune), Power. Every rule here was tested by a deliberate violation.

# REF arrives with the carrier's 2.74 mm skew, cancelled on the card by the header orientation (LO_DESIGN_INPUT.md 3.1):
# do not deskew here; allow the connector-pair limits of the carrier.
(rule "REF pair skew"
  (constraint skew (max 3mm) (within_diff_pairs))
  (condition "A.NetClass == 'Diff_100' && A.inDiffPair('*')"))
(rule "REF pair coupled"
  (constraint diff_pair_uncoupled (max 6mm))
  (condition "A.NetClass == 'Diff_100'"))

# RF lines stay on L1 over the solid L2 reference (GCPW); a layer change would need a via transition design
(rule "RF on L1 only"
  (layer inner)
  (constraint disallow track)
  (condition "A.NetClass == 'RF_50'"))
(rule "RF on L1 only, bottom"
  (layer "B.Cu")
  (constraint disallow track)
  (condition "A.NetClass == 'RF_50'"))

# GCPW gap: RF tracks keep 0.25 mm (ESTIMATE, from the JLC calculator later) to the GND pour and to other copper; pads keep the
# class clearance (QFN RF pins are 0.19-0.20 mm from their GND neighbours inside the footprints)
(rule "RF track gap"
  (constraint clearance (min 0.25mm))
  (condition "A.Type == 'Track' && A.NetClass == 'RF_50' && B.NetClass != 'RF_50' && B.Type != 'Pad'"))

# Charge pump and tune line: ~100 MHz/V on the VCO, keep other copper away (as Clock_SE on the carrier)
(rule "Tune line clearance"
  (constraint clearance (min 0.3mm))
  (condition "A.Type == 'Track' && A.NetClass == 'Analog_Tune' && B.NetClass != 'Analog_Tune' && B.Type != 'Pad'"))

# JLCPCB does not fill vias: no via in or near an SMD pad (carrier rule), except exposed / RF ground pads listed by ref + pad
(rule "No via in or near SMD pads"
  (constraint physical_hole_clearance (min 0.25mm))
  (condition "A.Type == 'Via' && B.Type == 'Pad' && B.Pad_Type == 'SMD' && (B.existsOnLayer('F.Cu') || B.existsOnLayer('B.Cu')) && !(@EXEMPT@)"))

(rule "PTH pad annular ring"
  (constraint annular_width (min 0.15mm))
  (condition "A.Type == 'Pad'"))

# (No standoff-vs-header courtyard exemption as on the carrier: the header is on the bottom, the hole courtyards are on
# the top, and DRC reports no overlap without a rule; tested 2026-11-05.)

(rule "Zone edge setback"
  (constraint edge_clearance (min 0.5mm))
  (condition "A.Type == 'Zone'"))
"""
DRU_EDGE = """
# The end-launch connector's pads run to the board edge by design
(rule "Edge launch at the board edge"
  (constraint edge_clearance (min 0mm))
  (condition "@EDGE@"))
"""

def write_rules(comps, nets):
    cls = classify(comps, nets)
    p = json.load(open(PRO))
    car = json.load(open(CARRIER_PRO))["board"]["design_settings"]
    ds = p.setdefault("board", {}).setdefault("design_settings", {})
    for k in ("defaults", "diff_pair_dimensions", "rule_severities", "rules", "track_widths", "via_dimensions",
              "teardrop_options", "teardrop_parameters", "zones_allow_external_fillets"):
        if k in car: ds[k] = json.loads(json.dumps(car[k]))
    ds["track_widths"] = sorted(set(ds["track_widths"]) | {0.35})
    ns = p.setdefault("net_settings", {})
    carcls = json.load(open(CARRIER_PRO))["net_settings"]["classes"]
    default = json.loads(json.dumps([c for c in carcls if c["name"] == "Default"][0]))
    ns["classes"] = [default]
    for name, (prio, tw, cl, vd, vdr, dw, dg) in NETCLASSES.items():
        c = json.loads(json.dumps(default))
        c.update(name=name, priority=prio, track_width=tw, clearance=cl, via_diameter=vd, via_drill=vdr,
                 diff_pair_width=dw or default["diff_pair_width"], diff_pair_gap=dg or default["diff_pair_gap"])
        ns["classes"].append(c)
    ns["netclass_patterns"] = [{"netclass": c, "pattern": n} for n, c in sorted(cls.items(), key=lambda kv: (kv[1], kv[0]))]
    ns["netclass_assignments"] = None
    with open(PRO, "w") as f: json.dump(p, f, indent=2, ensure_ascii=False); f.write("\n")
    ex = via_exempt()
    dru = DRU_HEAD.format(proj=PROJECT).replace("@EXEMPT@", " || ".join(f"(B.memberOfFootprint('{r}') && B.Pad_Number == '{n}')" for r, n in ex))
    if EDGE_REFS.get(PROJECT): dru += DRU_EDGE.replace("@EDGE@", " || ".join(f"A.Reference == '{r}'" for r in EDGE_REFS[PROJECT]))
    open(DRU, "w").write(dru)
    for c in NETCLASSES: log(f"{c}: {sum(1 for v in cls.values() if v == c)} nets")
    log("via-in-pad exemptions:", ", ".join(f"{r}.{n}" for r, n in ex))

if __name__ == "__main__":
    comps, nets = read_netlist()
    if "--rules" in sys.argv:
        if not os.path.exists(PCB): raise SystemExit("no board yet: run without --rules first")
        write_rules(comps, nets); sys.exit(0)
    if os.path.exists(PCB) and "--force" not in sys.argv:
        raise SystemExit(f"{PCB} exists: the board is hand-owned, refusing to overwrite (--force to regenerate from scratch)")
    build(comps, nets)
    finish_board_file()
    write_rules(comps, nets)
    log("done:", PCB)
