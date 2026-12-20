#!/usr/bin/env python3
"""Power dissipation of the converters and LDOs (carrier + three RMI cards).

Loads are the estimates in CARRIER_DESIGN_INPUT.md §3, LO_DESIGN_INPUT.md §3.10 and
RF_DESIGN_INPUT.md §4.8 (typ = expected, max = budget). LDO loss = (Vin - Vout) * Iout
+ Vin * Ignd. Buck loss = Pout * (1/eta - 1), eta ASSUMED (UNVERIFIED: the TI efficiency
curves are graphs, not in the text extracts; check Figure 6-x of the TPS62913 and the
LM53603 efficiency plots at 12 V in). Ignd, theta-JA from the datasheets in datasheets/.
"""

V12 = 12.0   # 12V_PROT (eFuse drop and the 2 mOhm-class losses ignored)

# Ground-pin current, mA, at the load noted (datasheet electrical tables)
def ign_7a47(i):  # 0.58 mA at 0 load (typ), 6.1 mA at 1 A (typ): linear interpolation
    return 0.58 + (6.1 - 0.58) * i
def ign_7a94(i):  # A: 15 mA typ at 0.1 mA, 41 mA typ at 1 A (electrical table, §6.5): linear between (same rule as power_tree.py)
    return (15 + (41 - 15) * i) * 1e-3
IGN_7A20 = 0.1e-3  # A, ~100 uA class: UNVERIFIED, negligible
IGN_MCP = 2e-6     # A, 2 uA typ, at light load (+ ground current vs load is graphs only)

THETA = {"TPS7A47": 32.5, "TPS7A94": 46.1, "TPS7A20": 50.0, "MCP1703": 62.0,
         "LM53603": 42.5, "TPS62913": 87.7}   # degC/W; TPS7A20 is UNVERIFIED


def ldo(name, vin, vout, iout, ign):
    p = (vin - vout) * iout + vin * ign
    return dict(name=name, vin=vin, vout=vout, iout=iout, p=p)


def buck(name, vout, iout, eta, part):
    pout = vout * iout
    return dict(name=name, vout=vout, iout=iout, pout=pout, eta=eta, p=pout * (1 / eta - 1), part=part)


def case(tag, c):
    """c: dict of load currents in A."""
    out = {}
    # --- mezzanine LDOs, per card ---
    # 5.0 V LDO output = its own loads + the input current of the 3.3 V LDO behind it
    lo_5v0 = c["lo_5v0"] + (c["lo_3v3"] + ign_7a94(c["lo_3v3"]))
    rf_5v0 = c["rf_pma"] + c["rf_3v3"] + IGN_7A20
    lo = [
        ldo("LO 6.0 V TPS7A47 (PMA3)", 6.5, 6.0, c["lo_6v0"], ign_7a47(c["lo_6v0"]) * 1e-3),
        ldo("LO 5.0 V TPS7A47", 6.5, 5.0, lo_5v0, ign_7a47(lo_5v0) * 1e-3),
        ldo("LO 3.3 V TPS7A94", 5.0, 3.3, c["lo_3v3"], ign_7a94(c["lo_3v3"])),
        ldo("LO VCO 5.1 V TPS7A47", 6.5, 5.1, c["lo_vco"], ign_7a47(c["lo_vco"]) * 1e-3),
    ]
    rf = [
        ldo("RF 5.0 V TPS7A47", 6.5, 5.0, rf_5v0, ign_7a47(rf_5v0) * 1e-3),
        ldo("RF 3.3 V TPS7A20", 5.0, 3.3, c["rf_3v3"], IGN_7A20),
        ldo("RF 10 V TPS7A47 (12V)", V12, 10.0, c["rf_10v"], ign_7a47(c["rf_10v"]) * 1e-3),
    ]
    # currents drawn from the carrier rails by the cards
    i6v5_lo = (c["lo_6v0"] + lo_5v0 + c["lo_vco"]
               + (ign_7a47(c["lo_6v0"]) + ign_7a47(lo_5v0) + ign_7a47(c["lo_vco"])) * 1e-3)
    i6v5_rf = rf_5v0 + ign_7a47(rf_5v0) * 1e-3
    i6v5 = i6v5_lo + 2 * i6v5_rf
    i12_mezz = c["lo_10v"] + 2 * c["rf_10v"]

    # --- carrier LDOs ---
    car = [
        ldo("3V3_A TPS7A94 (3V8)", 3.8, 3.3, c["a33"], ign_7a94(c["a33"])),
        ldo("3V3_CLK TPS7A94 (3V8)", 3.8, 3.3, c["clk"], ign_7a94(c["clk"])),
        ldo("1V8_A TPS7A94 (2V4)", 2.4, 1.8, c["a18"], ign_7a94(c["a18"])),
        ldo("1V8_D TPS7A94 (2V4)", 2.4, 1.8, c["d18"], ign_7a94(c["d18"])),
        ldo("3V3_D MCP1703 (5V0)", 5.0, 3.3, c["d33"], IGN_MCP),
        ldo("3V3_AON MCP1703 (12V)", V12, 3.3, c["aon"], IGN_MCP),
    ]
    # --- carrier bucks (loads include the LDO input currents) ---
    i3v8 = c["a33"] + c["clk"] + ign_7a94(c["a33"]) + ign_7a94(c["clk"])
    i2v4 = c["a18"] + c["d18"] + ign_7a94(c["a18"]) + ign_7a94(c["d18"])
    i5v0 = c["i9"] + c["d33"]
    bk = [
        buck("BUCK_6V5 LM53603", 6.5, i6v5, c["eta_6v5"], "LM53603"),
        buck("BUCK_5V0 TPS62913", 5.0, i5v0, c["eta_5v0"], "TPS62913"),
        buck("BUCK_3V8 TPS62913", 3.8, i3v8, c["eta_3v8"], "TPS62913"),
        buck("BUCK_2V4 TPS62913", 2.4, i2v4, c["eta_2v4"], "TPS62913"),
    ]
    print(f"\n=== {tag} ===")
    print(f"{'bucks':28s} {'Vout':>5s} {'Iout':>6s} {'Pout':>6s} {'eta':>5s} {'Ploss':>6s} {'dTj':>5s}")
    for b in bk:
        print(f"{b['name']:28s} {b['vout']:5.1f} {b['iout']:6.3f} {b['pout']:6.2f} {b['eta']:5.2f} "
              f"{b['p']:6.3f} {b['p'] * THETA[b['part']]:5.1f}")
    print(f"{'LDOs':28s} {'Vin':>5s} {'Vout':>5s} {'Iout':>6s} {'Ploss':>6s}")
    for grp, rows in (("carrier", car), ("LO card", lo), ("RF card (each)", rf)):
        print(f"  [{grp}]")
        for l in rows:
            part = next(k for k in THETA if k in l["name"])
            print(f"{l['name']:28s} {l['vin']:5.1f} {l['vout']:5.1f} {l['iout']:6.3f} {l['p']:6.3f}"
                  f"   dTj {l['p'] * THETA[part]:4.1f} K")
    p_bk = sum(b["p"] for b in bk)
    p_car = sum(l["p"] for l in car)
    p_lo = sum(l["p"] for l in lo)
    p_rf = sum(l["p"] for l in rf)
    # 12 V input power: bucks' input + the three direct-from-12V LDOs/linear
    pin_12 = (sum(b["pout"] + b["p"] for b in bk)
              + c["aon"] * V12 + i12_mezz * V12)
    ploss_total = p_bk + p_car + p_lo + 2 * p_rf
    print(f"Bucks {p_bk:.2f} W | carrier LDOs {p_car:.2f} W | LO card LDOs {p_lo:.2f} W | "
          f"2 x RF LDOs {2 * p_rf:.2f} W | total converter loss {ploss_total:.2f} W")
    print(f"12 V input for these rails ~ {pin_12:.2f} W, {pin_12 / V12:.2f} A "
          f"(buck inputs + 3V3_AON + mezzanine 12V pins, without the AFE/i9 internals beyond their rail loads)")
    # card inputs
    print(f"6V5 drawn: LO {i6v5_lo:.2f} A, RF {i6v5_rf:.2f} A each, total {i6v5:.2f} A "
          f"(slot limit 1.5 A each, LM53603 3 A)")
    return ploss_total


# LO loads from the datasheets (2026-11-05): PMA3 2 x 77 / 94 mA at 6 V; LMX2491 Vcp 10-19 mA + HSWA2 0.2 mA; LMX2491 Vcc 50 mA + logic;
# V940ME03-LF 26 / 32 mA on its own TPS7A47 (rev 0.3.9). lo_10v = 0: U12 / OPA210 option DNP. Keep in step with power_tree.py.
TYP = dict(lo_6v0=0.154, lo_5v0=0.015, lo_3v3=0.055, lo_vco=0.026, lo_10v=0.0,
           rf_pma=0.06, rf_3v3=0.01, rf_10v=0.009,       # RF: robust mode, 1 PMA3
           a33=0.008, clk=0.11, a18=0.20, d18=0.10, d33=0.05, aon=0.008, i9=0.60,
           eta_6v5=0.88, eta_5v0=0.90, eta_3v8=0.85, eta_2v4=0.82)
MAX = dict(lo_6v0=0.188, lo_5v0=0.020, lo_3v3=0.060, lo_vco=0.032, lo_10v=0.0,
           rf_pma=0.12, rf_3v3=0.01, rf_10v=0.010,       # RF: sensitive mode, both PMA3
           a33=0.010, clk=0.125, a18=0.244, d18=0.16, d33=0.085, aon=0.010, i9=0.80,
           eta_6v5=0.86, eta_5v0=0.88, eta_3v8=0.83, eta_2v4=0.80)

if __name__ == "__main__":
    case("typ (expected, robust mode)", TYP)
    case("max (budget, sensitive mode)", MAX)
