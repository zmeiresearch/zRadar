"""KiCad group-bus definitions shared by the generators. A bus label is PREFIX{ALIAS}; its member nets are PREFIX.MEMBER.
`RENAME` maps the legacy flat net names used in gen_projects.py / i9data.py to the bus member names."""
import re
RMI_MEMBERS = ["SPI_SCLK", "SPI_MOSI", "SPI_MISO", "SPI_CS0_N", "SPI_CS1_N", "GPIO0", "GPIO1", "GPIO2", "GPIO3", "GPIO4", "GPIO5",
               "I2C_SCL", "I2C_SDA", "PGOOD", "PRSNT_N"]
SERIES = RMI_MEMBERS[:11]                         # behind the 33 ohm series resistors on the slot sheet (the FPGA side is the bus member Jn.<sig>; the socket-side stub is unnamed on the owner's slot sheet, check_rmi follows the resistor)
LVDS_MEMBERS = [f"D{k}_{s}" for k in range(1, 9) for s in "PN"] + ["DCLK_P", "DCLK_N", "FCLK_P", "FCLK_N"]
CTL_MEMBERS = ["SCLK", "SDATA", "SEN", "SDOUT", "RESET", "PDN"]
MDI_MEMBERS = [f"D{k}_{s}" for k in range(1, 5) for s in "PN"]
IF_MEMBERS = ["IF1_P", "IF1_N", "IF2_P", "IF2_N"]

BUSES = {   # alias -> members, instance prefixes (a bus appears as PREFIX{ALIAS})
    "RMI": dict(members=RMI_MEMBERS, instances=["J1", "J2", "J3"]),
    "IF": dict(members=IF_MEMBERS, instances=["J1", "J2", "J3"]),
    "LVDS": dict(members=LVDS_MEMBERS, instances=["AFE"]),
    "CTL": dict(members=CTL_MEMBERS, instances=["AFE"]),
    "MDI": dict(members=MDI_MEMBERS, instances=["ETH1", "ETH2"]),
}

RENAME = {}
for j in ("J1", "J2", "J3"):
    for m in RMI_MEMBERS:
        RENAME[f"{j}_{m}_F" if m in SERIES else f"{j}_{m}"] = f"{j}.{m}"
for j in ("J1", "J2", "J3"):
    for m in IF_MEMBERS: RENAME[f"{j}_{m}"] = f"{j}.{m}"
for m in LVDS_MEMBERS: RENAME[f"AFE_{m}"] = f"AFE.{m}"
for m in CTL_MEMBERS: RENAME[f"AFE_{m}"] = f"AFE.{m}"
for e in ("ETH1", "ETH2"):
    for k in range(1, 5):
        for s in "PN": RENAME[f"{e}_{k}{s}"] = f"{e}.D{k}_{s}"

def bus_of(net):
    """(prefix, alias) if `net` is a bus member net, else None."""
    if "." not in net: return None
    prefix, member = net.split(".", 1)
    for alias, d in BUSES.items():
        if prefix in d["instances"] and member in d["members"]: return prefix, alias
    return None
def bus_label(prefix, alias): return f"{prefix}{{{alias}}}"

# ---- KiCad net-name conventions applied when a name is written to a schematic (the generators keep the legacy names)
# Active-low signals use KiCad's overbar markup, ~{NAME} (the _N suffix is kept for differential pairs only); a bus member
# keeps its instance prefix outside the markup (J1.~{SPI_CS0}).
ACTIVE_LOW = ("SPI_CS[01]", "PRSNT", "AD9508_RESET", "AD9508_SYNC", "FPGA_BTN_RESET", "BTN_RESET", "FT_RESET", "PWREN", "SUSPEND")
_AL_RE = re.compile(r"(.*?)(%s)_N" % "|".join(ACTIVE_LOW))
def alow(net):
    """Legacy net name -> KiCad name: ~{AD9508_RESET} for AD9508_RESET_N, J1.~{SPI_CS0} for J1.SPI_CS0_N, ~{RMI_SPI_CS0} for RMI_SPI_CS0_N."""
    m = _AL_RE.fullmatch(net)
    if not m: return net
    pre, base = m.groups()
    return f"{pre}~{{{base}}}" if pre.endswith(".") else f"~{{{pre}{base}}}"
def unalow(net):
    """KiCad name -> legacy name (for the checks that compare against the legacy tables)."""
    m = re.fullmatch(r"(.*\.)?~\{(.*)\}", net)
    if m: return f"{m.group(1) or ''}{m.group(2)}_N"
    return net

# ---- power nets are drawn as power symbols (value = net name), never as labels: +3V3_D, +6V5, 12V_PROT, 6V5_J1 ...
RAIL_RE = re.compile(r"^\+?\d+V\d*(_[A-Z0-9]+)?$")
def is_rail(net): return bool(RAIL_RE.match(net))

def fpga_net(name):
    """Net name on the fpga sheet for a net name from I9_SODIMM_ASSIGN.md: slot series signals continue to the slot sheet (pins of slot_Jn, drawn as the bus Jn{RMI} on the root sheet), then the bus rename applies."""
    for j in ("J1", "J2", "J3"):
        if name.startswith(j + "_") and name[3:] in SERIES: name += "_F"
    return RENAME.get(name, name)
