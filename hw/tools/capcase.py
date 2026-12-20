"""Capacitor case rule (hw/README.md, Conventions), one source for the generators and check_conv.py. The rule gives the SMALLEST case;
a larger case is never a finding (layout may enlarge parts for voltage, current, assembly or routing reasons).
  C <= 470 nF            0402
  470 nF < C <= 3.3 uF   0603
  C > 3.3 uF             0805; 1206 when the voltage is significant (rating >= 25 V and C >= 4.7 uF, or >= 35 V)
Values are written as in the schematic: '100n', '4u7', '3n3 C0G', '22u/10V', '10u/50V', '1n/2kV', '100n DNP'."""
import re

MULT = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3}
RANK = {"0201": 0, "0402": 1, "0603": 2, "0805": 3, "1206": 4, "1210": 5, "1812": 6}
FP = {k: f"Capacitor_SMD:C_{k}_{m}Metric" for k, m in
      (("0402", "1005"), ("0603", "1608"), ("0805", "2012"), ("1206", "3216"), ("1210", "3225"), ("1812", "4532"))}

# Exceptions to the rule, by owner decision: (project, reference) -> (value, case). Only that value in that case is exempt, so a later
# value or footprint change is checked again. Used by check_conv.py (check and --fix); listed in hw/README.md (Conventions).
EXCEPTIONS = {
    ("radar_carrier", "C867"): ("4u7", "0603"),   # owner, 2026-11-13: 0603 on purpose
    ("radar_carrier", "C872"): ("4u7", "0603"),
    ("radar_carrier", "C877"): ("4u7", "0603"),
    ("radar_carrier", "C888"): ("4u7", "0603"),
    ("radar_lo", "C122"): ("4u7/10V", "0603"),    # owner, 2026-11-13: U13 block copied from carrier U89, same case as C867
}

def exempt(proj, ref, val, fp):
    e = EXCEPTIONS.get((proj, ref))
    return bool(e) and val.strip() == e[0] and f"C_{e[1]}_" in (fp or "")

def parse(val):
    """-> (farad, volt or None), or None when the value is not a plain capacitance"""
    m = re.match(r"^(\d+)([pnuµm])(\d*)F?(?:\s+[A-Za-z0-9]+)*(?:/(\d+(?:\.\d+)?)(k?)V)?(?:\s+\S+)*$", val.strip())
    if not m: return None
    c = float(f"{m.group(1)}.{m.group(3) or '0'}") * MULT[m.group(2)]
    v = float(m.group(4)) * (1000 if m.group(5) else 1) if m.group(4) else None
    return c, v

def allowed(c, v):
    """-> smallest case"""
    if c <= 470e-9 * 1.001: return "0402"
    if c <= 3.3e-6 * 1.001: return "0603"
    return "1206" if v and ((v >= 25 and c >= 4.7e-6) or v >= 35) else "0805"

def default_fp(val):
    p = parse(val)
    return FP[allowed(*p)] if p else None

def violation(val, fp):
    """text describing the breach (case smaller than the minimum), or None (also None for values/footprints the rule does not cover)"""
    p, m = parse(val), re.search(r"C_(\d{4})_", fp or "")
    if not p or not m or m.group(1) not in RANK: return None
    lo = allowed(*p)
    return f"{m.group(1)}, want {lo} or larger" if RANK[m.group(1)] < RANK[lo] else None
