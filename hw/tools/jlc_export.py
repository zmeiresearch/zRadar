"""JLCPCB fabrication and assembly export for one KiCad project: Gerber ZIP, BOM, CPL and a check report.

    python3 -I hw/tools/jlc_export.py radar_carrier            # everything
    python3 -I hw/tools/jlc_export.py radar_carrier --bom --cpl  # only the assembly files
    python3 -I hw/tools/jlc_export.py radar_lo --strict         # exit 1 on any warning (e.g. a missing LCSC number)

Output: hw/_out/<project>/jlc/<project>-<rev>-{gerbers.zip,BOM.csv,CPL.csv,report.txt}; <rev> is the short git hash,
with "-dirty" when hw/<project>/ has uncommitted changes. Documentation: hw/README.md, "JLCPCB export".

Source of truth is the PCB file (what will be built), read from a temporary copy so the board is never modified and
KiCad may stay open. BOM fields come from the footprint properties, which F8 copies from the schematic symbols:
`LCSC` (also accepted: `LCSC Part #`, `LCSC Part`, `JLCPCB Part #`), `MPN`, `Manufacturer`.
Corrections (rotation / position offsets per footprint or per reference) and exclusions are read from
hw/tools/jlc_corrections.toml (shared) and hw/<project>/jlc.toml (optional, per project; its rules win)."""
import argparse, csv, fnmatch, math, os, re, shutil, subprocess, sys, tempfile, zipfile

HW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(HW, "tools"))
import kicad_env

LCSC_FIELDS = ("LCSC", "LCSC Part #", "LCSC Part", "JLCPCB Part #")
FAB_LAYERS = ["F.Paste", "B.Paste", "F.Silkscreen", "B.Silkscreen", "F.Mask", "B.Mask", "Edge.Cuts"]
DEFAULT_EXCLUDE = ["TP*"]          # test points are bare pads in this project


# ---------- S-expression reader (enough for .kicad_pcb) ----------
def sexp(text):
    tok = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')
    stack, cur = [], []
    for m in tok.finditer(text):
        t = m.group(0)
        if t == "(":
            stack.append(cur); cur = []
        elif t == ")":
            done, cur = cur, stack.pop(); cur.append(done)
        else:
            cur.append(t[1:-1].replace('\\"', '"') if t[0] == '"' else t)
    return cur[0]

def kids(node, name): return [c for c in node[1:] if isinstance(c, list) and c and c[0] == name]
def kid(node, name):
    k = kids(node, name); return k[0] if k else None


# ---------- board model ----------
def read_board(path):
    b = sexp(open(path, encoding="utf8").read())
    copper = [l[1] for l in kid(b, "layers")[1:] if l[1].endswith(".Cu")]
    setup = kid(b, "setup")
    aux = kid(setup, "aux_axis_origin") if setup else None
    origin = (float(aux[1]), float(aux[2])) if aux else (0.0, 0.0)
    fps = []
    for f in kids(b, "footprint"):
        props = {p[1]: p[2] for p in kids(f, "property")}
        attr = kid(f, "attr"); attr = attr[1:] if attr else []
        at = kid(f, "at")
        fps.append(dict(ref=props.get("Reference", "?"), value=props.get("Value", ""), lib=f[1], props=props,
                        attr=set(attr), dnp="dnp" in attr or kid(f, "dnp") is not None,
                        layer=kid(f, "layer")[1], x=float(at[1]), y=float(at[2]),
                        rot=float(at[3]) if len(at) > 3 else 0.0))
    pts = []
    for g in b[1:]:
        if isinstance(g, list) and g and g[0].startswith("gr_") and (kid(g, "layer") or [None, None])[1] == "Edge.Cuts":
            for key in ("start", "end", "mid", "center"):
                k = kid(g, key)
                if k: pts.append((float(k[1]), float(k[2])))
            for xy in kids(kid(g, "pts") or ["pts"], "xy"):
                pts.append((float(xy[1]), float(xy[2])))
    bbox = (min(p[0] for p in pts), min(p[1] for p in pts), max(p[0] for p in pts), max(p[1] for p in pts)) if pts else None
    return dict(copper=copper, origin=origin, fps=fps, bbox=bbox)


# ---------- configuration ----------
def load_toml(path):
    if not os.path.exists(path): return {}
    try:
        import tomllib
    except ImportError:
        raise SystemExit(f"{path} needs Python >= 3.11 (tomllib)")
    with open(path, "rb") as f: return tomllib.load(f)

def config(project):
    glob_ = load_toml(os.path.join(HW, "tools", "jlc_corrections.toml"))
    proj = load_toml(os.path.join(HW, project, "jlc.toml"))
    asm = proj.get("assembly", {})
    return dict(exclude=asm.get("exclude", DEFAULT_EXCLUDE), exclude_tht=asm.get("exclude_tht", False),
                ref_rules=proj.get("ref", []), fp_rules=proj.get("fp", []) + glob_.get("fp", []))

def matching_rule(fp, cfg):
    """First matching per-reference rule, else first footprint rule, else None."""
    for r in cfg["ref_rules"]:
        if fnmatch.fnmatchcase(fp["ref"], r["ref"]): return r, f"ref {r['ref']}"
    for r in cfg["fp_rules"]:
        if fnmatch.fnmatchcase(fp["lib"], r["match"]): return r, f"fp {r['match']}"
    return None, ""

def correction(fp, cfg):
    """(rotation offset, dx, dy, source) for a footprint from its matching rule."""
    r, src = matching_rule(fp, cfg)
    return (r.get("rotation", 0), r.get("dx", 0), r.get("dy", 0), src) if r else (0, 0, 0, "")


# Advisory only: the Fabrication Toolkit rotation database (third_party/README.md). Never applied to the CPL.
FTK_DB = os.path.join(HW, "tools", "third_party", "fabrication_toolkit_transformations.csv")
_ftk = None
def ftk_rotation(lib):
    """Rotation the Fabrication Toolkit database suggests for a footprint (lib:name), or None (first matching regex,
    searched in the name, or in lib:name when the regex has a colon, as the plugin does)."""
    global _ftk
    if _ftk is None:
        _ftk = []
        if os.path.exists(FTK_DB):
            with open(FTK_DB, newline="", encoding="utf8") as fh:
                _ftk = [(r["Regex To Match"].strip(), float(r["Rotation"])) for r in csv.DictReader(fh)]
    name = lib.split(":")[-1]
    return next((rot for rx, rot in _ftk if re.search(rx, lib if ":" in rx else name)), None)


# ---------- helpers ----------
def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: raise SystemExit(f"failed: {' '.join(cmd)}\n{r.stdout}{r.stderr}")

def native(cli, path):                       # Windows kicad-cli.exe under WSL needs Windows paths
    return subprocess.run(["wslpath", "-w", path], capture_output=True, text=True).stdout.strip() if cli.endswith(".exe") else path

def revision(project):
    git = lambda *a: subprocess.run(["git", "-C", HW, *a], capture_output=True, text=True).stdout.strip()
    h = git("rev-parse", "--short", "HEAD") or "nogit"
    return h + ("-dirty" if git("status", "--porcelain", "--", os.path.join(HW, project)) else "")

def natural(ref):
    m = re.match(r"([^\d]*)(\d*)", ref); return (m.group(1), int(m.group(2) or 0), ref)

def norm_value(v):
    """Comparison key for spellings of the same part: 100n = 100nF, 0R = 0Ohm = 0, 4k7 = 4.7k."""
    v = v.lower().replace(" ", "").replace("Ω", "").replace("ohm", "r")
    v = re.sub(r"^(\d+(?:\.\d+)?[pnuµm]?)f\b", r"\1", v)
    v = re.sub(r"^(\d+)([kmr])(\d+)", r"\1.\3\2", v)          # 4k7 -> 4.7k
    return re.sub(r"^(\d+(?:\.\d+)?)r$", r"\1", v)


# ---------- outputs ----------
def gerbers(cli, board_copy, copper, work, zip_path):
    gdir = os.path.join(work, "gerbers"); os.makedirs(gdir)
    run([cli, "pcb", "export", "gerbers", "-o", native(cli, gdir), "-l", ",".join(copper + FAB_LAYERS),
         "--subtract-soldermask", "--no-x2", "--check-zones", "--use-drill-file-origin", native(cli, board_copy)])
    run([cli, "pcb", "export", "drill", "-o", native(cli, gdir) + ("\\" if cli.endswith(".exe") else "/"),
         "--format", "excellon", "--drill-origin", "plot", "--excellon-units", "mm", "--excellon-zeros-format", "decimal",
         "--excellon-oval-format", "alternate", "--excellon-separate-th", native(cli, board_copy)])
    names = sorted(os.listdir(gdir))
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names: z.write(os.path.join(gdir, n), n)
    return names

def positions(cli, board_copy, work):
    """KiCad's own placement export (handles bottom-side conventions); coordinates from the aux origin, Y up."""
    out = os.path.join(work, "pos.csv")
    run([cli, "pcb", "export", "pos", "--format", "csv", "--units", "mm", "--side", "both",
         "--use-drill-file-origin", "-o", native(cli, out), native(cli, board_copy)])
    return {r["Ref"]: r for r in csv.DictReader(open(out, encoding="utf8"))}

def netlist_check(project, fps, warn):
    xml = os.path.join(HW, "_out", project, f"{project}.xml")
    if not os.path.exists(xml):
        warn(f"no netlist {os.path.relpath(xml, HW)}: PCB vs schematic not compared (run hw/tools/check.sh)"); return
    import xml.etree.ElementTree as ET
    sch = {c.get("ref"): c.findtext("value") for c in ET.parse(xml).iter("comp")}
    pcb = {f["ref"]: f["value"] for f in fps if "board_only" not in f["attr"]}
    only_s, only_p = sorted(set(sch) - set(pcb), key=natural), sorted(set(pcb) - set(sch), key=natural)
    diff = sorted((r for r in set(sch) & set(pcb) if sch[r] != pcb[r]), key=natural)
    if only_s or only_p or diff:
        warn("PCB not in sync with the schematic netlist (press F8, or re-run check.sh if the netlist is stale): "
             + "; ".join(x for x in (f"only in schematic: {', '.join(only_s)}" if only_s else "",
                                     f"only on PCB: {', '.join(only_p)}" if only_p else "",
                                     "value differs: " + ", ".join(f"{r} {sch[r]!r}/{pcb[r]!r}" for r in diff) if diff else "") if x))

def assembly(project, board, pos, cfg, bom_path, cpl_path, warn, info):
    ox, oy = board["origin"]
    placed, excluded, tht = [], [], []
    for f in sorted(board["fps"], key=lambda f: natural(f["ref"])):
        why = ("DNP" if f["dnp"] else "exclude_from_bom" if "exclude_from_bom" in f["attr"] else
               "board_only" if "board_only" in f["attr"] else
               "config exclude" if any(fnmatch.fnmatchcase(f["ref"], p) for p in cfg["exclude"]) else "")
        is_tht = "through_hole" in f["attr"]
        if not why and is_tht and cfg["exclude_tht"]: why = "through-hole (exclude_tht)"
        if why: excluded.append((f["ref"], why)); continue
        if f["ref"] not in pos: warn(f"{f['ref']}: missing from KiCad's position export (footprint marked exclude_from_pos_files?)"); continue
        if is_tht: tht.append(f["ref"])
        placed.append(f)

    # checks on what will be placed
    for f in placed:
        if re.search(r"\bDNP\b", f["value"], re.I): warn(f"{f['ref']}: value {f['value']!r} says DNP but the DNP flag is not set, so it is placed")
        if f["value"].strip() in ("", "~") or f["value"].upper() == re.match(r"[A-Za-z]*", f["ref"]).group(0).upper():
            warn(f"{f['ref']}: placeholder value {f['value']!r}")
        if board["bbox"]:
            x0, y0, x1, y1 = board["bbox"]
            if not (x0 <= f["x"] <= x1 and y0 <= f["y"] <= y1): warn(f"{f['ref']}: placed outside the board outline")

    groups = {}
    for f in placed:
        lcsc = next((f["props"][k] for k in LCSC_FIELDS if f["props"].get(k, "").strip()), "")
        key = (f["value"], f["lib"], lcsc)
        groups.setdefault(key, []).append(f)
    lines = sorted(groups.items(), key=lambda kv: (kv[0][1].split(":")[-1], natural(kv[1][0]["ref"])))
    missing = [refs for (v, fp, lc), refs in lines if not lc]
    if missing:
        msg = f"{len(missing)} of {len(lines)} BOM lines have no LCSC number (add an `LCSC` field to the symbols, then F8)"
        if len(missing) < len(lines):
            msg += ": " + "; ".join(f"{g[0]['value']} ({g[0]['ref']}{'…' if len(g) > 1 else ''})" for g in missing)
        warn(msg)
    seen = {}
    for (v, fp, lc), refs in lines:
        k = (norm_value(v), fp.split(":")[-1])
        if k in seen and seen[k] != v: warn(f"same part spelled differently, two BOM lines: {seen[k]!r} and {v!r} ({fp.split(':')[-1]})")
        seen.setdefault(k, v)
    # one BOM line per LCSC number: JLC merges lines that share a part and shows them with quantity 0 (2026-11-20)
    merged, at = [], {}
    for (v, fp, lc), refs in lines:
        if lc and lc in at:
            i = at[lc]; (v0, fp0, _), refs0 = merged[i]
            if fp0 != fp: warn(f"LCSC {lc} on different footprints: {fp0.split(':')[-1]}, {fp.split(':')[-1]}")
            merged[i] = ((v0 if v in v0.split(" / ") else f"{v0} / {v}", fp0, lc), sorted(refs0 + refs, key=lambda f: natural(f["ref"])))
        else:
            if lc: at[lc] = len(merged)
            merged.append(((v, fp, lc), refs))
    for (v, fp, lc), refs in merged:
        if " / " in v: info(f"LCSC {lc}: one BOM line for the values {v}")
    lines = merged

    with open(bom_path, "w", newline="", encoding="utf8") as fh:
        w = csv.writer(fh)
        w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #", "Quantity", "MPN", "Manufacturer", "Type"])
        for (v, fp, lc), refs in lines:
            p = refs[0]["props"]
            w.writerow([v, ",".join(f["ref"] for f in refs), fp.split(":")[-1], lc, len(refs), p.get("MPN", ""),
                        p.get("Manufacturer", ""), "THT" if refs[0]["ref"] in tht else "SMD"])

    corrected, advice = [], {}
    with open(cpl_path, "w", newline="", encoding="utf8") as fh:
        w = csv.writer(fh)
        w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
        for f in placed:
            r = pos[f["ref"]]
            drot, dx, dy, src = correction(f, cfg)
            x, y = float(r["PosX"]), float(r["PosY"])
            if dx or dy:                                  # offset given in footprint coordinates (KiCad: Y down), rotate with the part
                a = math.radians(f["rot"])
                sx = -1 if r["Side"] == "bottom" else 1
                x += sx * (dx * math.cos(a) + dy * math.sin(a))
                y += -(-dx * math.sin(a) + dy * math.cos(a))
            if src: corrected.append(f"{f['ref']} ({src}: {drot:+g}°, {dx:+g}/{dy:+g} mm)")
            sug = ftk_rotation(f["lib"])
            rule, _ = matching_rule(f, cfg)
            if sug is not None and (rule or {}).get("advisory", True) and (not src and sug % 360 or src and (sug - drot) % 360):
                advice.setdefault((f["lib"], src, drot, sug), []).append(f["ref"])
            w.writerow([f["ref"], f"{x:.4f}mm", f"{y:.4f}mm", "Top" if r["Side"] == "top" else "Bottom",
                        f"{(float(r['Rot']) + drot) % 360:g}"])

    info(f"assembly: {len(placed)} placements, {len(lines)} BOM lines, "
         f"{sum(1 for f in placed if f['layer'] == 'B.Cu')} on the bottom side")
    info(f"excluded ({len(excluded)}): " + ", ".join(f"{r} [{w}]" for r, w in excluded))
    if tht: info(f"through-hole parts placed ({len(tht)}; JLC charges extra, `exclude_tht = true` leaves them for hand soldering; "
                 f"their KiCad anchor is often pin 1, check the position in JLC's preview): {', '.join(tht)}")
    info(f"corrections applied ({len(corrected)}): " + (", ".join(corrected) if corrected else "none"))
    if advice:
        info("rotation advisory (Fabrication Toolkit database, NOT applied; check these in JLC's preview, then add a rule to "
             "jlc_corrections.toml or jlc.toml, rotation = 0 if the part is right as it is):")
        for (lib, src, drot, sug), refs in sorted(advice.items(), key=lambda kv: natural(kv[1][0])):
            ours = f"ours {drot:+g}° ({src})" if src else "no confirmed rule"
            info(f"  {', '.join(refs)} {lib.split(':')[-1]}: {ours}, database suggests {sug:+g}°")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog="Documentation: hw/README.md, section 'JLCPCB export'.")
    ap.add_argument("project", help="KiCad project directory under hw/, e.g. radar_carrier")
    ap.add_argument("--gerbers", action="store_true", help="Gerber ZIP (with Excellon drill files)")
    ap.add_argument("--bom", action="store_true", help="BOM (JLC format)")
    ap.add_argument("--cpl", action="store_true", help="CPL / placement file (JLC format)")
    ap.add_argument("--strict", action="store_true", help="exit 1 if there is any warning")
    a = ap.parse_args()
    want_all = not (a.gerbers or a.bom or a.cpl)
    board_path = os.path.join(HW, a.project, f"{a.project}.kicad_pcb")
    if not os.path.exists(board_path): raise SystemExit(f"no board file {os.path.relpath(board_path, HW)}")

    cli, cfg, rev = kicad_env.cli(), config(a.project), revision(a.project)
    out = os.path.join(HW, "_out", a.project, "jlc"); os.makedirs(out, exist_ok=True)
    stem = os.path.join(out, f"{a.project}-{rev}")
    report, warnings = [], []
    info = report.append
    def warn(msg): warnings.append(msg)

    work = tempfile.mkdtemp(prefix="jlc_", dir=out)
    try:
        for ext in (".kicad_pcb", ".kicad_pro", ".kicad_dru"):          # export from a copy: never touches the real board
            src = os.path.join(HW, a.project, a.project + ext)
            if os.path.exists(src): shutil.copy2(src, work)
        board_copy = os.path.join(work, f"{a.project}.kicad_pcb")
        board = read_board(board_copy)
        if board["bbox"]:
            x0, y0, x1, y1 = board["bbox"]
            info(f"board: {x1 - x0:.2f} × {y1 - y0:.2f} mm (Edge.Cuts extremes), {len(board['copper'])} copper layers "
                 f"({', '.join(board['copper'])}), placement origin {board['origin']}")
        else: warn("no Edge.Cuts outline found")
        if want_all or a.gerbers:
            names = gerbers(cli, board_copy, board["copper"], work, stem + "-gerbers.zip")
            info(f"gerbers: {len(names)} files in {os.path.relpath(stem + '-gerbers.zip', HW)}")
        if want_all or a.bom or a.cpl:
            netlist_check(a.project, board["fps"], warn)
            assembly(a.project, board, positions(cli, board_copy, work), cfg, stem + "-BOM.csv", stem + "-CPL.csv", warn, info)
    finally:
        shutil.rmtree(work, ignore_errors=True)

    text = [f"JLC export {a.project} at {rev}", *report, f"warnings ({len(warnings)}):", *[f"  - {w}" for w in warnings]]
    open(stem + "-report.txt", "w", encoding="utf8").write("\n".join(text) + "\n")
    print("\n".join(text)); print(f"files: {os.path.relpath(stem, HW)}-*")
    if a.strict and warnings: sys.exit(1)


if __name__ == "__main__":
    main()
