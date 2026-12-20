"""Check connector pin nets in the exported netlists against the RMI pinout (MEZZ_INTERFACE.md section 2)."""
import sys, os, re, xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(__file__))
import busdefs
from busdefs import SERIES
HW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def doc_pinout():
    """Parse the pin table of MEZZ_INTERFACE.md section 2 (independent of the generator)."""
    rmi = {}
    for line in open(f"{HW}/../MEZZ_INTERFACE.md", encoding="utf8"):
        m = re.match(r"\|\s*(\d+)\s*\|\s*([A-Za-z0-9_]+)\s*\|\s*(\d+)\s*\|\s*([A-Za-z0-9_]+)\s*\|", line)
        if m: rmi[int(m.group(1))] = m.group(2); rmi[int(m.group(3))] = m.group(4)
    assert len(rmi) == 40, f"parsed {len(rmi)} pins from MEZZ_INTERFACE.md"
    return rmi
RMI = doc_pinout()
def nets_of(xmlpath):
    t = ET.parse(xmlpath).getroot(); out = {}; nodes = {}
    vals = {c.get("ref"): c.findtext("value") for c in t.find("components")}
    for net in t.find("nets"):
        name = busdefs.unalow(net.get("name").rsplit("/", 1)[-1]).replace(".", "_")      # ~{SPI_CS0} -> SPI_CS0_N (legacy names of the pin table)
        nodes[name] = [(node.get("ref"), node.get("pin")) for node in net]
        for ref, pin in nodes[name]: out.setdefault(ref, {})[pin] = name
    def through_series(ref, pin):
        """Net on the far side of a 33 ohm series resistor, if the pin's net is only the pin plus that resistor (the slot sheet leaves the stub unnamed)."""
        others = [n for n in nodes[out[ref][pin]] if n != (ref, pin)]
        if len(others) != 1 or not others[0][0].startswith("R") or vals[others[0][0]] != "33": return None
        r, p = others[0]; return out[r]["2" if p == "1" else "1"]
    return out, through_series
RF_UNUSED = {"SPI_SCLK", "SPI_MOSI", "SPI_MISO", "GPIO1", "GPIO2", "GPIO3", "REF_P", "REF_N", "IF2_P", "IF2_N"}   # keep in step with mezz_rmi("radar_rf", unused=...)
bad = 0
for proj, refs in (("radar_lo", {"J1": "RMI_"}), ("radar_rf", {"J1": "RMI_"}), ("radar_carrier", {"J1": "J1_", "J2": "J2_", "J3": "J3_"})):
    n, through_series = nets_of(f"{HW}/_out/{proj}/{proj}.xml")
    for ref, pre in refs.items():
        for pin, sig in RMI.items():
            got = n.get(ref, {}).get(str(pin), "<none>")
            if sig == "GND" or (sig == "PRSNT_N" and proj != "radar_carrier"): want = "GND"
            elif sig in ("6V5", "12V"): want = (f"{sig}_RMI" if proj != "radar_carrier" else f"SLOT_{sig}")      # carrier: the reused slot sheet names the filtered rails SLOT_6V5 / SLOT_12V
            elif proj == "radar_carrier" and sig in SERIES:                                                    # behind a 33 ohm series resistor: check the bus member on its FPGA side
                want = pre + sig; got = through_series(ref, str(pin)) or f"{got} (not a 2-node stub to a 33 ohm resistor)"
            else: want = pre + sig
            if proj == "radar_carrier" and sig in ("REF_P", "REF_N") and ref != "J3":
                want = sig                       # J1/J2: the slot sheet's own REF_P/REF_N net, ending at a no-connect flag on the slot's sheet pin at the top level (ERC checks the flag)
            elif proj == "radar_rf" and sig in RF_UNUSED:
                want = "unconnected"             # left open on the RF card (no-connect flag, gen_projects.py mezz_rmi unused=, RF rev 0.3.4)
                if got.startswith("unconnected"): got = want
            elif proj == "radar_carrier" and sig in ("AUX_P", "AUX_N"):
                want = "unconnected"             # no-connect flag: the netlist names these unconnected-(J2-Pad27)
                if got.startswith("unconnected"): got = want
            if got != want: print(f"MISMATCH {proj} {ref} pin {pin}: {got} != {want}"); bad += 1
print("RMI pin check:", "OK" if not bad else f"{bad} mismatches")
