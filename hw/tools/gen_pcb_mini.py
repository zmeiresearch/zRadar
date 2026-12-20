#!/usr/bin/env python3
"""Create the INITIAL PCB of the mini-carrier (hw/radar_minicarrier) and its design rules.

Run with a Python that has pcbnew (KiCad's own on macOS), KiCad closed:
    "$(python3 -I hw/tools/kicad_env.py python)" hw/tools/gen_pcb_mini.py           # new board + rules
    "$(python3 -I hw/tools/kicad_env.py python)" hw/tools/gen_pcb_mini.py --rules   # rules only (board untouched)

Board (once; hand-owned from then on, the script refuses to overwrite it), arrangement from
design/MINI_CARRIER_DESIGN_INPUT.md section 6 (owner 2026-12-08; 150 x 70 mm, card left turned 180 deg, then DevKit, then power: owner 2026-12-11):
  * 2-layer JLCPCB, 1.6 mm FR-4, 1 oz (stack-up numbers UNVERIFIED, JLC standard 2-layer), outline 150 x 70 mm,
    origin at the top-left corner. From the left: card area, DevKit strip, power strip (input at the right short edge).
  * Card area 95 x 65 mm at x = 0..95, y = 2.5..67.5, card turned 180 deg (header edge facing right): card (x, y) ->
    board (95 - x, 67.5 - y) (both top views; MEZZ_INTERFACE.md 1a):
    M3 standoffs H1-H4 3.5 mm from the card corners, RMI socket J20 (top side) with pin 1 (8.77, 8.37), pin 2 (6.23, 8.37),
    pin 39 (8.77, 56.63) in card coordinates = the card header pads (gen_pcb_mezz.py HEADER_PADS); asserted.
  * DevKit sockets J30 (DevKit J1) and J31 (DevKit J3) 22.86 mm apart, pin 1 at the top: Espressif drawing
    (DXF_ESP32-S3-DevKitC-1_V1.1_20220429): pin 1 is 1.40 mm from the antenna-end edge (62.74 - 8.00 - 21 x 2.54), the last
    pin 8.00 mm from the USB end. DevKit board centred in the height (owner): the module antenna (~7 mm) reaches ~3.6 mm over
    the top edge and lies ~3.4 mm over the board. J30 column 8.14 mm from the card edge.
  * extra M3 standoffs H5/H6 at the far right corners (board-only, GND).
  * footprints and nets from the netlist (paths = symbol UUID paths, so F8 matches them); everything else parked
    below the board, grouped by sheet. GND pour on B.Cu (solid GND on the bottom, design input section 6).
  * Dwgs.User: card outline and DevKit outline (antenna overhang ~7 mm, scaled from the drawing, ESTIMATE).
Rules (also with --rules): the LO card's board rules, severities, track/via lists and its Default / Power / Diff_100
netclasses (radar_lo.kicad_pro, owner-tuned); .kicad_dru: the LO card's generic rules (REF pair, no via in SMD pads,
PTH annular ring, zone setback), without the RF / tune-line rules, plus the carrier's standoff-vs-socket courtyard exemption.
"""
import json, os, subprocess, sys
import xml.etree.ElementTree as ET
import pcbnew

HERE = os.path.dirname(os.path.abspath(__file__))
HW = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import kicad_env

PROJECT = "radar_minicarrier"
PROJ = os.path.join(HW, PROJECT)
PCB, PRO, DRU = (os.path.join(PROJ, PROJECT + ext) for ext in (".kicad_pcb", ".kicad_pro", ".kicad_dru"))
NETLIST = os.path.join(HW, "_out", PROJECT, PROJECT + ".xml")
LO_PRO = os.path.join(HW, "radar_lo", "radar_lo.kicad_pro")
SHARE = kicad_env.share()
MM = pcbnew.FromMM
OX, OY = 40.0, 40.0                                       # board origin on the page (aux / grid origin)
def V(x, y): return pcbnew.VECTOR2I(MM(OX + x), MM(OY + y))
BW, BH = 150.0, 70.0                                      # 70 mm high (owner 2026-12-11)
CY = (BH - 65.0) / 2                                      # card area x = 0..95, y = CY..CY+65 (centred, owner 2026-12-11)
def card(cx, cy): return (95.0 - cx, CY + 65.0 - cy)    # card coordinates -> board: card turned 180 deg, header edge facing right

SOCKET_PADS = {k: card(*v) for k, v in {"1": (8.77, 8.37), "2": (6.23, 8.37), "39": (8.77, 56.63), "40": (6.23, 56.63)}.items()}
HOLES = {"H1": card(3.5, 3.5), "H2": card(3.5, 61.5), "H3": card(91.5, 3.5), "H4": card(91.5, 61.5)}
DK_ROW = 22.86
DK_X = 95.0 + 8.14                                        # J30 (DevKit J1) column, 8.14 mm from the card edge (owner 2026-12-11); J31 = J30 + 22.86
DK_PIN1_Y = (BH - 62.74) / 2 + 1.40                       # DevKit board (62.74 mm) centred in the height (owner 2026-12-11)
FEET = {"H5": (BW - 3.5, 3.5), "H6": (BW - 3.5, BH - 3.5)}   # extra M3 standoffs at the far right corners (owner 2026-12-11), board-only
DEVKIT = {"J30": (DK_X, DK_PIN1_Y), "J31": (DK_X + DK_ROW, DK_PIN1_Y)}

# JLC standard 2-layer 1.6 mm (UNVERIFIED: JLC capability page, not a datasheet): 1 oz copper, FR-4 core
STACK2 = [("F.Cu", "copper", 0.035, None, None), ("dielectric 1", "core", 1.51, "FR4", 4.5), ("B.Cu", "copper", 0.035, None, None)]
CLASSES = ("Power", "Diff_100")                           # copied from the LO card with Default
POWER = ("+", "12V_RAW", "SW_6V5", "SW_12V", "SNS_6V5", "SNS_12V", "B1_PH", "B2_PH")     # rails, card switch paths, buck switch nodes
DIFF = ("REF_P", "REF_N")

def log(*a): print(*a, file=sys.stderr)

def read_netlist():
    os.makedirs(os.path.dirname(NETLIST), exist_ok=True)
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

def classify(nets):
    cls = {}
    for name, _ in nets:
        short = name.rsplit("/", 1)[-1]
        if short.startswith(POWER) or short in POWER: cls[name] = "Power"
        elif short in DIFF: cls[name] = "Diff_100"
    return cls

def load_fp(libnick, name):
    d = os.path.join(HW, "lib", "radar.pretty") if libnick == "radar" else os.path.join(SHARE, "footprints", libnick + ".pretty")
    fp = pcbnew.FootprintLoad(d, name)
    if fp is None: raise SystemExit(f"footprint not found: {libnick}:{name}")
    return fp

def pad_xy(fp, num):
    p = [q for q in fp.Pads() if q.GetNumber() == num][0].GetPosition()
    return (round(pcbnew.ToMM(p.x) - OX, 2), round(pcbnew.ToMM(p.y) - OY, 2))

def place_pads(fp, want, what):
    """Top side; tries the four rotations so that the given pads land on the wanted positions."""
    for rot in (0, 90, 180, 270):
        fp.SetOrientationDegrees(rot)
        k0 = next(iter(want)); x1, y1 = pad_xy(fp, k0); tx, ty = want[k0]
        fp.Move(pcbnew.VECTOR2I(MM(tx - x1), MM(ty - y1)))
        if all(abs(a - b) < 0.02 for k, w in want.items() for a, b in zip(pad_xy(fp, k), w)): return rot
    raise SystemExit(f"{what}: no rotation puts the pads on {want}")

def rect(b, x0, y0, x1, y1, layer, w=0.1):
    for (p, q) in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0))):
        s = pcbnew.PCB_SHAPE(b); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetStart(V(*p)); s.SetEnd(V(*q))
        s.SetLayer(layer); s.SetWidth(MM(w)); b.Add(s)

def text(b, s, x, y, layer, size=1.2):
    t = pcbnew.PCB_TEXT(b); t.SetText(s); t.SetPosition(V(x, y)); t.SetLayer(layer)
    t.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size))); t.SetTextThickness(MM(size * 0.15)); b.Add(t)

def build(comps, nets):
    b = pcbnew.BOARD()
    b.SetCopperLayerCount(2)
    tb = b.GetTitleBlock()
    tb.SetTitle(f"{PROJECT} (initial PCB)"); tb.SetRevision("0.1")
    tb.SetComment(1, "2-layer JLCPCB 1.6 mm FR-4 1 oz; rules from the LO card in .kicad_pro / .kicad_dru (gen_pcb_mini.py)")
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
        fp.SetExcludedFromBOM("exclude_from_bom" in c["props"])     # library mounting holes are excluded by default; follow the symbol
        for k, v in c["fields"].items():
            if k != "Footprint" and v:
                try: fp.GetField(k).SetText(v) if fp.HasField(k) else fp.SetField(k, v)
                except Exception as e: log("field", c["ref"], k, e)
        for pad in fp.Pads():
            hit = pin_net.get((c["ref"], pad.GetNumber()))
            if hit: pad.SetNet(netinfo[hit[0]]); pad.SetPinFunction(hit[1])
        b.Add(fp)
        r = c["ref"]
        if r == "J20": log("J20 rotation:", place_pads(fp, SOCKET_PADS, "J20")); fp.SetLocked(True)
        elif r in DEVKIT:
            x, y = DEVKIT[r]; log(r, "rotation:", place_pads(fp, {"1": (x, y), "22": (x, y + 21 * 2.54)}, r)); fp.SetLocked(True)
        elif r in HOLES: fp.SetPosition(V(*HOLES[r])); fp.SetLocked(True)
        else: staged.append((c["sheet"], r, fp))
    # park the rest below the board, one shelf per sheet
    y0, row_w, gap = OY + BH + 15, BW, 2.5
    x = y = rowh = 0.0; cur = None
    for sheet, ref, fp in sorted(staged, key=lambda s: (s[0], s[1])):
        bb = fp.GetBoundingBox(True); w, h = pcbnew.ToMM(bb.GetWidth()), pcbnew.ToMM(bb.GetHeight())
        if sheet != cur or x + w > row_w:
            y += rowh + (6 if sheet != cur else gap); x = 0.0; rowh = 0.0; cur = sheet
        fp.Move(pcbnew.VECTOR2I(MM(OX + x) - bb.GetLeft(), MM(y0 + y) - bb.GetTop()))
        x += w + gap; rowh = max(rowh, h)
    for r, (hx, hy) in FEET.items():
        h = load_fp("MountingHole", "MountingHole_3.2mm_M3_Pad")
        h.SetReference(r); h.SetValue("M3 standoff, GND"); h.SetPosition(V(hx, hy))
        h.SetBoardOnly(True); h.SetExcludedFromBOM(True); h.SetLocked(True)
        for p in h.Pads(): p.SetNet(netinfo["GND"])
        b.Add(h)
    rect(b, 0, 0, BW, BH, pcbnew.Edge_Cuts)
    # guides on Dwgs.User: card outline, DevKit board and its antenna overhang (ESTIMATE ~7 mm, 18 mm wide module)
    rect(b, 0, CY, 95.0, CY + 65.0, pcbnew.Dwgs_User, 0.15)
    text(b, "card 95 x 65 (11 mm stack), header edge right", 47.5, BH / 2, pcbnew.Dwgs_User, 1.5)
    dx0, dy0 = DK_X - 1.27, DK_PIN1_Y - 1.40
    rect(b, dx0, dy0, dx0 + 25.4, dy0 + 62.74, pcbnew.Dwgs_User, 0.15)
    mx = dx0 + 12.7
    rect(b, mx - 9, dy0 - 7.0, mx + 9, dy0, pcbnew.Dwgs_User, 0.15)
    text(b, "DevKitC-1 (USB end)", mx, dy0 + 60.5, pcbnew.Dwgs_User, 1.2)
    text(b, f"{PROJECT.upper()} rev 0.1  JLC 2L", 47.5, BH - 1.3, pcbnew.F_SilkS)
    z = pcbnew.ZONE(b); z.SetLayer(pcbnew.B_Cu); z.SetNet(netinfo["GND"])
    z.SetLocalClearance(MM(0.2)); z.SetMinThickness(MM(0.15))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL); z.SetThermalReliefGap(MM(0.2)); z.SetThermalReliefSpokeWidth(MM(0.3))
    o = z.Outline(); o.NewOutline()
    for (zx, zy) in [(0.3, 0.3), (BW - 0.3, 0.3), (BW - 0.3, BH - 0.3), (0.3, BH - 0.3)]: o.Append(MM(OX + zx), MM(OY + zy))
    b.Add(z)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    pcbnew.SaveBoard(PCB, b)

def finish_board_file():
    """Stack-up block and the footprint mask-bridge permission (as on the LO card and the carrier)."""
    import re
    s = open(PCB).read()
    lines = ['    (stackup', '      (layer "F.SilkS" (type "Top Silk Screen"))', '      (layer "F.Paste" (type "Top Solder Paste"))',
             '      (layer "F.Mask" (type "Top Solder Mask") (thickness 0.01))']
    for name, ty, th, mat, er in STACK2:
        l = f'      (layer "{name}" (type "{ty}") (thickness {th})'
        if mat: l += f' (material "{mat}") (epsilon_r {er}) (loss_tangent 0.02)'
        lines.append(l + ')')
    lines += ['      (layer "B.Mask" (type "Bottom Solder Mask") (thickness 0.01))', '      (layer "B.Paste" (type "Bottom Solder Paste"))',
              '      (layer "B.SilkS" (type "Bottom Silk Screen"))', '      (copper_finish "HAL lead-free")', '      (dielectric_constraints no)', '    )']
    m = re.search(r'\n\t\(setup\n', s)
    if not m or "(stackup" in s: raise SystemExit("unexpected board file (setup / stackup)")
    s = s[:m.end()] + "\n".join(lines) + "\n" + s[m.end():]
    s = re.sub(r'\(paper "[^"]*"\)', '(paper "A3")', s)
    s, n = re.subn(r'\(allow_soldermask_bridges_in_footprints no\)', '(allow_soldermask_bridges_in_footprints yes)', s)
    if n != 1: raise SystemExit("allow_soldermask_bridges_in_footprints entry not found")
    open(PCB, "w").write(s)

def via_exempt():
    """Large SMD GND pads of ICs (exposed pads, SOT-223 tabs) where thermal vias belong; read from the board."""
    b = pcbnew.LoadBoard(PCB)
    out = set()
    for fp in b.GetFootprints():
        if not fp.GetReference().startswith("U"): continue
        for p in fp.Pads():
            if p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD or p.GetNetname() != "GND": continue
            sz = p.GetSize(pcbnew.F_Cu)
            if pcbnew.ToMM(sz.x) * pcbnew.ToMM(sz.y) >= 2.0: out.add((fp.GetReference(), p.GetNumber()))
    return sorted(out)

DRU_HEAD = """(version 1)
# radar_minicarrier custom rules (gen_pcb_mini.py): the LO card's generic rules (radar_lo.kicad_dru), JLCPCB 2-layer.
# Every rule was tested by a deliberate violation on the LO card (2026-11-05).

# REF pair to the card (100 ohm termination on the card): connector-pair limits as on the carrier / LO card
(rule "REF pair skew"
  (constraint skew (max 3mm) (within_diff_pairs))
  (condition "A.NetClass == 'Diff_100' && A.inDiffPair('*')"))
(rule "REF pair coupled"
  (constraint diff_pair_uncoupled (max 6mm))
  (condition "A.NetClass == 'Diff_100'"))

# JLCPCB does not fill vias: no via in or near an SMD pad (LO card value 0.15 mm, owner), except large IC ground pads
(rule "No via in or near SMD pads"
  (constraint physical_hole_clearance (min 0.15mm))
  (condition "A.Type == 'Via' && B.Type == 'Pad' && B.Pad_Type == 'SMD' && (B.existsOnLayer('F.Cu') || B.existsOnLayer('B.Cu'))@EXEMPT@"))

(rule "PTH pad annular ring"
  (constraint annular_width (min 0.15mm))
  (condition "A.Type == 'Pad'"))

# Same RMI geometry as on the carrier: the M3 standoff pads reach into the socket courtyard (carrier rule, owner-accepted)
(rule "Standoff vs socket courtyard"
  (constraint courtyard_clearance (min -0.6mm))
  (condition "(A.Reference == 'H1' || A.Reference == 'H2' || A.Reference == 'H3' || A.Reference == 'H4') && B.Reference == 'J20'"))

# DevKit J3 alternatives (owner 2026-12-17): J31 (900 mil, Espressif) and J32 (1000 mil, clones) sit 2.54 mm apart, only one fitted;
# the 1x22 socket courtyards (x = +/-1.77 mm) overlap by 1.0 mm
(rule "DevKit J31/J32 alternative sockets"
  (constraint courtyard_clearance (min -1.1mm))
  (condition "(A.Reference == 'J31' && B.Reference == 'J32') || (A.Reference == 'J32' && B.Reference == 'J31')"))

(rule "Zone edge setback"
  (constraint edge_clearance (min 0.5mm))
  (condition "A.Type == 'Zone'"))
"""

def write_rules(nets):
    cls = classify(nets)
    p = json.load(open(PRO))
    lo = json.load(open(LO_PRO))
    src = lo["board"]["design_settings"]
    ds = p.setdefault("board", {}).setdefault("design_settings", {})
    for k in ("defaults", "diff_pair_dimensions", "rule_severities", "rules", "track_widths", "via_dimensions",
              "teardrop_options", "teardrop_parameters", "zones_allow_external_fillets"):
        if k in src: ds[k] = json.loads(json.dumps(src[k]))
    ns = p.setdefault("net_settings", {})
    ns["classes"] = [json.loads(json.dumps(c)) for c in lo["net_settings"]["classes"] if c["name"] in ("Default",) + CLASSES]
    ns["netclass_patterns"] = [{"netclass": c, "pattern": n} for n, c in sorted(cls.items(), key=lambda kv: (kv[1], kv[0]))]
    ns["netclass_assignments"] = None
    with open(PRO, "w") as f: json.dump(p, f, indent=2, ensure_ascii=False); f.write("\n")
    ex = via_exempt()
    cond = (" && !(" + " || ".join(f"(B.memberOfFootprint('{r}') && B.Pad_Number == '{n}')" for r, n in ex) + ")") if ex else ""
    open(DRU, "w").write(DRU_HEAD.replace("@EXEMPT@", cond))
    for c in CLASSES: log(f"{c}: {sum(1 for v in cls.values() if v == c)} nets")
    log("via-in-pad exemptions:", ", ".join(f"{r}.{n}" for r, n in ex) or "none")

if __name__ == "__main__":
    comps, nets = read_netlist()
    if "--rules" in sys.argv:
        if not os.path.exists(PCB): raise SystemExit("no board yet: run without --rules first")
        write_rules(nets); sys.exit(0)
    if os.path.exists(PCB) and "--force" not in sys.argv:
        raise SystemExit(f"{PCB} exists: the board is hand-owned, refusing to overwrite (--force to regenerate from scratch)")
    build(comps, nets)
    finish_board_file()
    write_rules(nets)
    log("done:", PCB)
