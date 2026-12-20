"""Propose LCSC part numbers for a JLC BOM (from jlc_export.py) by querying JLCPCB's own parts search.

    python3 -I hw/tools/lcsc_map.py radar_carrier [--boards 2] [--refresh]

Reads   hw/_out/<project>/jlc/<project>-*-BOM.csv (newest) and hw/_out/<project>/<project>.xml (netlist, check.sh).
Writes  hw/_out/<project>/jlc/lcsc_map.csv and lcsc_map.md: one proposal + alternatives per BOM line, for review.
Nothing is written into KiCad; applying the numbers is a separate, owner-approved step.
Search responses are cached in hw/_out/lcsc_cache/ (--refresh re-queries); they are untrusted data, parsed as JSON only.

Selection rules (passives): same case size, same value; capacitors rated >= the BOM voltage or, when the BOM gives none,
>= the rating needed by the rails on the capacitor's nets (RAIL_RATING); C0G when the BOM says so, otherwise X7R/X7S
(X5R accepted from 1 uF up, flagged); resistors 1 % or better (0 ohm: any). Ranking: enough stock for --boards
(x qty, +10 % attrition), then Basic < Preferred extended < Extended, then dielectric/tolerance, then stock.
Other parts: searched by MPN (SPECIAL), exact model prefix match. Lines with a placeholder value are reported, not mapped.
A BOM line that already carries an LCSC number (schematic `LCSC` field, F8) is not re-chosen: the number is looked up
and its stock reported."""
import argparse, csv, glob, hashlib, json, math, os, re, sys, time, urllib.request
import xml.etree.ElementTree as ET

HW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList"
CACHE = os.path.join(HW, "_out", "lcsc_cache")

# Minimum capacitor rating per net, used only when the BOM value carries no voltage (a floor, not a preference).
# 12 V input side: eFuse OVP 15.7 V max, TVS clamp higher -> 25 V; 6V5 and 5V0 -> 10 V; lower rails -> 6.3 V.
RAIL_RATING = [(r"12V|B[235]_VIN|SLOT_12V", 25), (r"6V5|LM_VCC", 10), (r"\+5V0|B5_", 10), (r".*", 6.3)]
UNKNOWN_NET_RATING = 16          # auto-named nets: no rail known, be conservative

# Search keyword and accepted model prefixes for non-passive lines, keyed by BOM comment (value) or ref.
TI, MCHP = "Texas Instruments", "Microchip"
SPECIAL = {
    "AFE5801IRGCT": ("AFE5801", ["AFE5801IRGC"]),
    "AD9508BCPZ": ("AD9508", ["AD9508BCPZ"]),
    "SN74LV1T32DBVR": ("SN74LV1T32DBVR", ["SN74LV1T32DBV"]),
    "74LVC1G17": ("74LVC1G17 SOT-23-5", ["SN74LVC1G17DBV", "74LVC1G17GV", "SN74LVC1G17DBVR"]),
    "74LVC1G07": ("74LVC1G07 SOT-23-5", ["SN74LVC1G07DBV", "74LVC1G07GV"]),
    "74LVC1G04": ("74LVC1G04 SOT-23-5", ["SN74LVC1G04DBV", "74LVC1G04GV"]),
    "USBLC6-2SC6": ("USBLC6-2SC6", ["USBLC6-2SC6"]),
    "FT2232HL": ("FT2232HL", ["FT2232HL"]),
    "93LC46B-I/SN": ("93LC46B", ["93LC46B-I/SN", "93LC46BT-I/SN"]),
    "TPS25921ADR": ("TPS25921A", ["TPS25921ADR"]),
    "MCP1703T-3302E/DB": ("MCP1703", ["MCP1703T-3302E/DB", "MCP1703-3302E/DB"]),
    "TPS7A9401DSCR": ("TPS7A9401DSCR", ["TPS7A9401DSC"]),
    "TPS62913RPUR": ("TPS62913", ["TPS62913RPU"]),
    "LM53603AMPWP": ("LM53603AMPWP", ["LM53603AMPWP"]),
    "SMBJ15A": ("SMBJ15A", ["SMBJ15A"]),
    "XGL4030-222MEC": ("XGL4030-222", ["XGL4030-222"]),
    "4.7u Isat>=4A": ("SRP7028A-4R7M", ["SRP7028A-4R7"]),
    "8R@100MHz >=5A (BLE18PS080SN1)": ("BLE18PS080SN1", ["BLE18PS080SN1"]),
    "CCHD-950X-25-100.000": ("CCHD-950", ["CCHD-950X-25-100"]),
    "12 MHz": ("12MHz 3225 crystal", None),                     # generic: filtered by description
    "RJMG201K21120FR": ("RJMG201K21120FR", ["RJMG201K21120FR"]),
    "USB-C": ("USB4105-GF-A", ["USB4105-GF-A"]),
    "RESET": ("KMR221GLFS", ["KMR2"]),
    "Colorlight i9": ("1473149-4", ["1473149-4"]),                # value is the module; the part placed is the socket
    "RMI socket": ("Female Header 2.54mm 2x20P", None),
    "12 V screw terminal": ("MKDS 1,5/ 2-5,08", ["MKDS 1,5/ 2-5,08", "1715721"]),
    "Barrel jack 5.5/2.1": ("DC barrel jack 5.5x2.1 horizontal", None),
}
# Expected manufacturer per special line (a same-named second source ranks lower and is flagged).
BRAND = {"AFE5801IRGCT": TI, "AD9508BCPZ": "Analog Devices", "SN74LV1T32DBVR": TI, "74LVC1G17": TI + "|Nexperia",
         "74LVC1G07": TI + "|Nexperia", "74LVC1G04": TI + "|Nexperia", "USBLC6-2SC6": "STMicroelectronics", "FT2232HL": "FTDI", "93LC46B-I/SN": MCHP,
         "TPS25921ADR": TI, "MCP1703T-3302E/DB": MCHP, "TPS7A9401DSCR": TI, "TPS62913RPUR": TI, "LM53603AMPWP": TI,
         "XGL4030-222MEC": "Coilcraft", "4.7u Isat>=4A": "Bourns", "8R@100MHz >=5A (BLE18PS080SN1)": "Murata",
         "CCHD-950X-25-100.000": "Crystek", "RJMG201K21120FR": "Amphenol", "USB-C": "GCT|Global Connector", "RESET": "C&K",
         "Colorlight i9": "TE", "U.FL": "Hirose", "12 V screw terminal": "Phoenix"}
NOTE = {"93LC46B-I/SN": "93LC46BT-I/SN = same part on tape",
        "MCP1703T-3302E/DB": "SOT-223 version; the A version has had no stock (2026-11-20)",
        "AFE5801IRGCT": "IRGCR = same part on a 2000-piece reel, IRGCT = 250"}
REF_SPECIAL = {"J96": "U.FL", "J97": "U.FL", "J98": "U.FL", "J99": "U.FL"}
SPECIAL["U.FL"] = ("U.FL-R-SMT-1", ["U.FL-R-SMT-1"])
PLACEHOLDER = {"FB"}

# Owner decisions per project (CARRIER_DESIGN_INPUT.md rev 0.4.36). OWNER_SUPPLIED: bought and hand-soldered by the
# owner, reported but not mapped. (The owner-accepted parts of rev 0.4.36 are in the schematic since rev 0.4.37;
# U60-U62, U82, U500, U83, U92 moved to JLC on 2026-11-20, rev 0.4.40.)
OWNER_SUPPLIED = {"radar_carrier": {"Y95": "CCHD-950 from Mouser", "J20": "magjack, hand-soldered",
                                    "D60": "orange 0805 from comet.bg", "D502": "orange 0805 from comet.bg",
                                    "SW501": "hand-soldered (owner, 2026-11-03)", "U93": "LCSC stock 0, owner buys and solders",
                                    **{r: "Extended capacitor, owner buys and solders" for r in
                                       ("C73 C816 "
                                        "C817 C818 C819 C820 C840 C850").split()},
                                    **{r: "comet.bg stock (Sofia), owner solders" for r in
                                       "R811 R813 R847 R819 R854 R872".split()}}}
MANUAL = {"JTAG pogo landing": "pogo landing pads for the module JTAG: not a JLC part"}


# ---------- search ----------
def search(keyword, base=False, size=100, refresh=False):
    body = {"keyword": keyword, "currentPage": 1, "pageSize": size}
    if base: body["componentLibraryType"] = "base"
    key = hashlib.sha1(json.dumps(body, sort_keys=True).encode()).hexdigest()[:16]
    path = os.path.join(CACHE, key + ".json")
    if os.path.exists(path) and not refresh:
        return [c for c in json.load(open(path, encoding="utf8"))["list"] if real(c)]
    req = urllib.request.Request(API, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r: data = json.load(r)
            break
        except Exception as e:
            if attempt == 2: raise SystemExit(f"search failed for {keyword!r}: {e}")
            time.sleep(2)
    page = ((data.get("data") or {}).get("componentPageInfo") or {})
    lst = [dict(code=x.get("componentCode"), model=x.get("componentModelEn") or "", brand=x.get("componentBrandEn") or "",
                lib=x.get("componentLibraryType"), pref=bool(x.get("preferredComponentFlag")),
                stock=int(x.get("stockCount") or 0), pkg=x.get("componentSpecificationEn") or "",
                desc=x.get("describe") or "", price=float(x.get("initialPrice") or 0),
                attrs={a.get("attribute_name_en"): a.get("attribute_value_name") for a in x.get("attributes") or []})
           for x in page.get("list") or []]
    os.makedirs(CACHE, exist_ok=True)
    json.dump({"query": body, "list": lst}, open(path, "w", encoding="utf8"))
    time.sleep(0.3)
    return [c for c in lst if real(c)]

def real(c):
    """JLC lists placeholder entries (brand 'JLCPCB Assembly', C99... codes, nominal price, no stock): not orderable."""
    return c["code"] and not c["code"].startswith("C99") and c["brand"] != "JLCPCB Assembly"

def libtype(c): return "Basic" if c["lib"] == "base" else "Preferred" if c["pref"] else "Extended"
def librank(c): return {"Basic": 0, "Preferred": 1, "Extended": 2}[libtype(c)]


# ---------- value parsing ----------
SI = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "": 1, "k": 1e3, "K": 1e3, "M": 1e6}

def cap_value(v):
    m = re.match(r"\s*(\d+(?:\.\d+)?)([pnuµ])(\d*)", v)
    if not m: return None
    return float(m.group(1) + ("." + m.group(3) if m.group(3) else "")) * SI[m.group(2)]

def bom_voltage(v):
    m = re.search(r"/\s*(\d+(?:\.\d+)?)\s*(k?)V", v)
    return float(m.group(1)) * (1000 if m.group(2) else 1) if m else None

def res_value(v):
    v = v.strip().split()[0]
    if re.fullmatch(r"0(R|Ohm|Ω)?", v): return 0.0
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([kKM]?)(\d*)(?:R|Ohm|Ω)?", v)
    if not m: return None
    num = m.group(1) + ("." + m.group(3) if m.group(3) else "")
    return float(num) * SI[m.group(2)]

def fmt_ohm(r):
    if r == 0: return "0Ω"
    for s, f in (("M", 1e6), ("k", 1e3), ("", 1)):
        if r >= f: return f"{r / f:g}{s}Ω"
    return f"{r:g}Ω"

def fmt_far(c):
    for s, f in (("uF", 1e-6), ("nF", 1e-9), ("pF", 1e-12)):
        if c >= f * 0.999: return f"{c / f:g}{s}"
    return f"{c}F"

def d_cap(desc):
    m = re.search(r"(\d+(?:\.\d+)?)\s*([pnuµm])F", desc); return float(m.group(1)) * SI[m.group(2)] if m else None
def d_volt(desc):
    m = re.search(r"(?<![\d.])(\d+(?:\.\d+)?)\s*(k?)V(?![a-z])", desc); return float(m.group(1)) * (1000 if m.group(2) else 1) if m else None
def d_res(desc):
    m = re.search(r"(\d+(?:\.\d+)?)\s*([mkKM]?)Ω", desc); return float(m.group(1)) * SI[m.group(2)] if m else None
def d_tol(desc):
    m = re.search(r"±\s*(\d+(?:\.\d+)?)%", desc); return float(m.group(1)) if m else 99
def d_diel(desc):
    m = re.search(r"\b(C0G|NP0|X7R|X7S|X5R|X6S|X7T|Y5V|Z5U)\b", desc); return (m.group(1) if m else "?").replace("NP0", "C0G")
def close(a, b): return a is not None and b is not None and math.isclose(a, b, rel_tol=1e-3, abs_tol=1e-15)

def case_of(fp):
    m = re.search(r"_(0201|0402|0603|0805|1206|1210|1812|2010|2512)_", fp + "_"); return m.group(1) if m else None


# ---------- netlist: rating needed per capacitor ----------
def rail_needs(xml_path):
    nets = {}
    if not os.path.exists(xml_path): return nets
    for n in ET.parse(xml_path).getroot().iter("net"):
        name = n.get("name").split("/")[-1]
        for nd in n.iter("node"): nets.setdefault(nd.get("ref"), []).append(name)
    need = {}
    for ref, names in nets.items():
        v = 0
        for nm in names:
            if nm == "GND": continue
            if nm.startswith("Net-"): v = max(v, UNKNOWN_NET_RATING); continue
            v = max(v, next(r for pat, r in RAIL_RATING if re.search(pat, nm)))
        need[ref] = v or 6.3
    return need


# ---------- per-line candidate selection ----------
def choose_cap(line, need_v, qty_need, refresh):
    val = cap_value(line["Comment"]); case = case_of(line["Footprint"])
    c0g = "C0G" in line["Comment"].upper() or "NP0" in line["Comment"].upper()
    if val is None or case is None: return None, [], "value or case not parsed"
    kw = f"{fmt_far(val)} {case}"
    cands = {c["code"]: c for c in search(kw, refresh=refresh) + search(kw, base=True, refresh=refresh)
             + search(kw + (" C0G" if c0g else " X7R"), refresh=refresh)}.values()
    ok = []
    for c in cands:
        if c["pkg"] != case or not close(d_cap(c["desc"]), val): continue
        v, diel = d_volt(c["desc"]), d_diel(c["desc"])
        if v is None or v < need_v: continue
        if c0g and diel != "C0G": continue
        if not c0g and diel not in ("C0G", "X7R", "X7S", "X7T") and not (diel in ("X5R", "X6S") and val >= 1e-6): continue
        ok.append(c)
    drank = lambda c: {"C0G": 0, "X7R": 0, "X7S": 1, "X7T": 1, "X6S": 2, "X5R": 2}.get(d_diel(c["desc"]), 3)
    ok.sort(key=lambda c: (c["stock"] < qty_need, librank(c), drank(c), -c["stock"]))
    note = f"rating >= {need_v:g} V" + (" (from nets)" if bom_voltage(line["Comment"]) is None else " (BOM)")
    if ok and d_diel(ok[0]["desc"]) in ("X5R", "X6S"): note += "; X5R/X6S: check DC-bias derating"
    return (ok[0] if ok else None), ok[1:4], note

def choose_res(line, qty_need, refresh, case=None, value=None):
    val = res_value(line["Comment"]) if value is None else value
    case = case or case_of(line["Footprint"])
    if val is None or case is None: return None, [], "value or case not parsed"
    kw = f"{fmt_ohm(val)} {case}"
    cands = {c["code"]: c for c in search(kw, refresh=refresh) + search(kw, base=True, refresh=refresh)
             + (search(kw + " ±1%", refresh=refresh) if val else [])}.values()
    ok = [c for c in cands if c["pkg"] == case and "Resistor" in c["desc"] and close(d_res(c["desc"]), val)
          and (val == 0 or d_tol(c["desc"]) <= 1)]
    ok.sort(key=lambda c: (c["stock"] < qty_need, librank(c), -c["stock"]))
    note = "" if val == 0 or d_res_e96(val) else "value not in E96: nearest standard value needed"
    return (ok[0] if ok else None), ok[1:4], note

E96 = [100,102,105,107,110,113,115,118,121,124,127,130,133,137,140,143,147,150,154,158,162,165,169,174,178,182,187,191,
       196,200,205,210,215,221,226,232,237,243,249,255,261,267,274,280,287,294,301,309,316,324,332,340,348,357,365,374,
       383,392,402,412,422,432,442,453,464,475,487,499,511,523,536,549,562,576,590,604,619,634,649,665,681,698,715,732,
       750,768,787,806,825,845,866,887,909,931,953,976]
E24 = [100,110,120,130,150,160,180,200,220,240,270,300,330,360,390,430,470,510,560,620,680,750,820,910]
def d_res_e96(r):
    m = r / 10 ** math.floor(math.log10(r)) * 100
    return any(math.isclose(m, e, rel_tol=1e-3) for e in E96 + E24)

def choose_bead(line, qty_need, refresh):
    m = re.match(r"\s*(\d+)\s*(?:R|Ohm|Ω)\s*[@/]\s*100\s*MHz", line["Comment"])
    case = case_of(line["Footprint"])
    if not m or not case: return None, [], "bead value not parsed"
    z = int(m.group(1)); kw = f"{z}Ω@100MHz {case}"
    cands = {c["code"]: c for c in search(kw, refresh=refresh) + search(kw, base=True, refresh=refresh)}.values()
    ok = [c for c in cands if c["pkg"] == case and re.search(rf"(?<!\d){z}\s*Ω\s*@\s*100\s*MHz", c["desc"])]
    cur = lambda c: float((re.search(r"(\d+(?:\.\d+)?)\s*A\b", c["desc"]) or [0, 0])[1] or 0)
    ok.sort(key=lambda c: (c["stock"] < qty_need, librank(c), -cur(c), -c["stock"]))
    return (ok[0] if ok else None), ok[1:4], "check rated current against the rail"

def choose_inductor(line, qty_need, refresh):
    val = cap_value(line["Comment"].replace("u", "u"))  # '10u' -> 1e-5 via the same parser
    case = case_of(line["Footprint"])
    kw = f"{val * 1e6:g}uH {case}"
    cands = {c["code"]: c for c in search(kw, refresh=refresh) + search(kw, base=True, refresh=refresh)}.values()
    ok = []
    for c in cands:
        m = re.search(r"(\d+(?:\.\d+)?)\s*([nuµ])H", c["desc"])
        if c["pkg"] == case and m and close(float(m.group(1)) * SI[m.group(2)], val): ok.append(c)
    cur = lambda c: max([float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*A\b", c["desc"])] or
                        [float(x) / 1000 for x in re.findall(r"(\d+)\s*mA", c["desc"])] or [0])
    ok = [c for c in ok if cur(c) >= 0.3]
    ok.sort(key=lambda c: (c["stock"] < qty_need, librank(c), -cur(c), -c["stock"]))
    return (ok[0] if ok else None), ok[1:4], "requirement (design input rev 0.4.4): Isat >= 0.3 A, DCR <= 0.5 ohm, SRF >= 30 MHz; check DCR/SRF"

def choose_led(line, qty_need, refresh):
    colour = next((c for c in ("green", "orange", "red", "yellow", "blue") if c in line["Comment"].lower()
                   or (c == "orange" and "ORGN" in line["Comment"])), None)
    case = case_of(line["Footprint"])
    note = "" if colour else "colour not set in the design: green proposed"
    colour = colour or "green"
    kw = f"{colour} LED {case}"
    cands = {c["code"]: c for c in search(kw, refresh=refresh) + search(f"LED {case}", base=True, refresh=refresh)}.values()
    col = lambda c: " ".join(str(v) for k, v in c.get("attrs", {}).items() if k and "olor" in k).lower() + " " + c["desc"].lower()
    ok = [c for c in cands if c["pkg"] == case and colour in col(c)]
    ok.sort(key=lambda c: (c["stock"] < qty_need, librank(c), -c["stock"]))
    if not ok: note = (f"no {colour} {case} LED at LCSC; Basic 0805 colours: green C2297, yellow C2296, red C84256. " + note).strip()
    return (ok[0] if ok else None), ok[1:4], note

def choose_special(key, line, qty_need, refresh):
    kw, prefixes = SPECIAL[key]
    cands = {c["code"]: c for c in search(kw, refresh=refresh)}.values()
    if prefixes:
        ok = [c for c in cands if any(c["model"].upper().replace(" ", "").startswith(p.upper().replace(" ", "")) for p in prefixes)]
    else:
        ok = list(cands)
        if key == "12 MHz":
            ok = [c for c in ok if "12MHz" in c["desc"].replace(" ", "") and "3225" in (c["pkg"] + c["desc"]).replace("3.2x2.5", "3225")]
        if key == "RMI socket":
            ok = [c for c in ok if re.search(r"2\s*[x*]\s*20", c["desc"] + c["model"]) and "2.54" in c["desc"]]
        if key == "Barrel jack 5.5/2.1":
            ok = [c for c in ok if "5.5" in c["desc"] and ("2.1" in c["desc"] or "2.0" in c["desc"])]
    brand = BRAND.get(key)
    other = lambda c: bool(brand) and not re.search(brand, c["brand"], re.I)
    ok.sort(key=lambda c: (other(c), c["stock"] < qty_need, librank(c), -c["stock"]))
    note = {"Colorlight i9": "the value names the module; the placed part is the TE 1473149-4 socket",
            "12 MHz": "generic search: check load capacitance (C70/C71 18 pF) and tolerance for the FT2232H",
            "RMI socket": "generic search: check height and pin length against the mezzanine headers",
            "Barrel jack 5.5/2.1": "generic search: footprint is KiCad's BarrelJack_Horizontal, check the pin-out",
            "RESET": "KMR2 series, check actuation force variant"}.get(key, NOTE.get(key, ""))
    if ok and other(ok[0]): note = (f"second source ({ok[0]['brand']}), no {brand} part found. " + note).strip()
    return (ok[0] if ok else None), ok[1:4], note


def special_key(v):
    return v if v in SPECIAL else next((k for k in SPECIAL if v.startswith(k + " ")), None)

def classify(line):
    v, fp, refs = line["Comment"], line["Footprint"], line["Designator"].split(",")
    r0 = refs[0]
    if v in PLACEHOLDER: return "placeholder"
    if any(v.startswith(k) for k in MANUAL): return "manual"
    if r0 in REF_SPECIAL or special_key(v): return "special"
    if r0.startswith("FB"): return "bead"
    if fp.startswith("C_"): return "cap"
    if fp.startswith("CP_"): return "elco"
    if fp.startswith("R_"): return "res"
    if fp.startswith("LED_"): return "led"
    if r0.startswith("L") and v.startswith("0R"): return "zero_link"
    if r0.startswith("L"): return "inductor"
    return "unknown"

def choose_elco(line, qty_need, refresh):
    val = cap_value(line["Comment"]); v = bom_voltage(line["Comment"])
    dia = f'{float(re.search(r"D(\d+(?:\.\d+)?)mm", line["Footprint"]).group(1)):g}'
    kw = f"{val * 1e6:g}uF {v:g}V aluminum electrolytic"
    cands = {c["code"]: c for c in search(kw, refresh=refresh)}.values()
    ok = [c for c in cands if close(d_cap(c["desc"]), val) and (d_volt(c["desc"]) or 0) >= v
          and re.search(rf"D{re.escape(dia)}(?![\d])", c["pkg"].replace(" ", "")) and "Plugin" in c["pkg"]]
    ok.sort(key=lambda c: (c["stock"] < qty_need, librank(c), -c["stock"]))
    return (ok[0] if ok else None), ok[1:4], f"through-hole, D{dia} mm: check pitch and ESR (damping role, design input)"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project"); ap.add_argument("--boards", type=int, default=2); ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args()
    jdir = os.path.join(HW, "_out", a.project, "jlc")
    boms = sorted(glob.glob(os.path.join(jdir, f"{a.project}-*-BOM.csv")), key=os.path.getmtime)
    if not boms: raise SystemExit(f"no BOM in {jdir}: run jlc_export.py {a.project} first")
    need = rail_needs(os.path.join(HW, "_out", a.project, f"{a.project}.xml"))
    rows = []
    for line in csv.DictReader(open(boms[-1], encoding="utf8")):
        refs = line["Designator"].split(","); qty = len(refs)
        qneed = math.ceil(qty * a.boards * 1.1) + 2
        kind = classify(line); best, alts, note = None, [], ""
        own = OWNER_SUPPLIED.get(a.project, {})
        if all(r in own for r in refs):
            rows.append(dict(line=line, qty=qty, kind="owner", best=None, alts=[], tht=line.get("Type") == "THT",
                             note="owner-supplied: " + "; ".join(sorted({own[r] for r in refs}))))
            continue
        if any(r in own for r in refs): note = "line mixes owner-supplied and other references: split the line. "
        if line.get("LCSC Part #", "").strip():
            code = line["LCSC Part #"].strip()
            best = next((c for c in search(code, refresh=a.refresh) if c["code"] == code), None)
            note += "LCSC number from the schematic"
            kind = "schematic"
        elif kind == "cap":
            bv = bom_voltage(line["Comment"])
            nv = bv if bv is not None else max(need.get(r, UNKNOWN_NET_RATING) for r in refs)
            best, alts, note = choose_cap(line, nv, qneed, a.refresh)
        elif kind == "res": best, alts, note = choose_res(line, qneed, a.refresh)
        elif kind == "zero_link":
            best, alts, note = choose_res(line, qneed, a.refresh, case="1206", value=0.0)
            note = "fitted as a 0 ohm 1206 link on the 1210 pads (design input rev 0.4.7)"
        elif kind == "bead": best, alts, note = choose_bead(line, qneed, a.refresh)
        elif kind == "inductor": best, alts, note = choose_inductor(line, qneed, a.refresh)
        elif kind == "led": best, alts, note = choose_led(line, qneed, a.refresh)
        elif kind == "elco": best, alts, note = choose_elco(line, qneed, a.refresh)
        elif kind == "special":
            key = REF_SPECIAL.get(refs[0]) or special_key(line["Comment"])
            best, alts, note = choose_special(key, line, qneed, a.refresh)
        elif kind == "placeholder": note = "placeholder value: choose the part first"
        elif kind == "manual": note = next(t for k, t in MANUAL.items() if line["Comment"].startswith(k))
        else: note = "no rule for this line"
        if kind not in ("placeholder", "manual") and best is None: note = ("NOT FOUND at JLC/LCSC. " + note).strip()
        elif best and best["stock"] < qneed: note = (f"stock {best['stock']} < {qneed} needed. " + note).strip()
        rows.append(dict(line=line, qty=qty, kind=kind, best=best, alts=alts, note=note, tht=line.get("Type") == "THT"))

    out_csv = os.path.join(jdir, "lcsc_map.csv")
    with open(out_csv, "w", newline="", encoding="utf8") as f:
        w = csv.writer(f)
        w.writerow(["Comment", "Footprint", "Qty", "Designator", "Type", "LCSC", "Library", "Model", "Brand", "Package",
                    "Stock", "Unit USD", "Description", "Alternatives", "Note"])
        for r in rows:
            b = r["best"] or {}
            w.writerow([r["line"]["Comment"], r["line"]["Footprint"], r["qty"], r["line"]["Designator"], r["line"].get("Type", ""),
                        b.get("code", ""), libtype(b) if b else "", b.get("model", ""), b.get("brand", ""), b.get("pkg", ""),
                        b.get("stock", ""), f"{b['price']:.4f}" if b else "", b.get("desc", "")[:120],
                        " ".join(f"{c['code']}({libtype(c)[0]})" for c in r["alts"]), r["note"]])

    smt = [r for r in rows if not r["tht"]]
    n = lambda pred: sum(1 for r in smt if pred(r))
    ext = [r for r in smt if r["best"] and libtype(r["best"]) == "Extended"]
    ext_codes = sorted({r["best"]["code"] for r in ext})
    md = [f"# LCSC mapping proposal: {a.project}", "",
          f"Source: `{os.path.basename(boms[-1])}`, {len(rows)} BOM lines; stock checked for {a.boards} assembled boards "
          "(+10 % attrition). Generated by `hw/tools/lcsc_map.py`; review before applying.", "",
          f"SMT lines: {len(smt)}; Basic {n(lambda r: r['best'] and libtype(r['best']) == 'Basic')}, "
          f"Preferred {n(lambda r: r['best'] and libtype(r['best']) == 'Preferred')}, Extended {len(ext)}, "
          f"owner-supplied {n(lambda r: r['kind'] == 'owner')}, not mapped {n(lambda r: not r['best'] and r['kind'] != 'owner')}. THT lines (hand soldering): {len(rows) - len(smt)}.",
          f"Unique Extended part numbers (JLC charges a loading fee per unique Extended part): {len(ext_codes)}.", "",
          "| Comment | Footprint | Qty | LCSC | Lib | Model | Stock | USD | Note |", "|---|---|---|---|---|---|---|---|---|"]
    for r in sorted(rows, key=lambda r: (r["tht"], r["best"] is not None, r["kind"])):
        b = r["best"] or {}
        md.append(f"| {r['line']['Comment']} | {r['line']['Footprint'].split(':')[-1]} | {r['qty']} | {b.get('code', '—')} | "
                  f"{(libtype(b) if b else '—') + (' THT' if r['tht'] else '')} | {b.get('model', '')} | {b.get('stock', '')} | "
                  f"{b['price']:.3f} | {r['note']} |" if b else
                  f"| {r['line']['Comment']} | {r['line']['Footprint'].split(':')[-1]} | {r['qty']} | — | {'THT' if r['tht'] else '—'} | | | | {r['note']} |")
    open(os.path.join(jdir, "lcsc_map.md"), "w", encoding="utf8").write("\n".join(md) + "\n")
    print("\n".join(md[:7]))
    print(f"wrote {os.path.relpath(out_csv, HW)} and lcsc_map.md")

if __name__ == "__main__":
    main()
