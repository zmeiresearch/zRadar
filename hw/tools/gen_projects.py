"""Scaffold the three radar KiCad projects (LO, RF, carrier). Re-running overwrites the generated sheets,
so once you start editing a sheet in KiCad, remove it from SHEETS_TO_GENERATE (or run with --only)."""
import os, sys
from collections import defaultdict
sys.path.insert(0, os.path.dirname(__file__))
import busdefs, kicad_gen, capcase
from kicad_gen import Sheet, uid, write_project, POWER_RE, GLOBAL_EXTRA
kicad_gen.NET_RENAME.update(busdefs.RENAME)

HW = os.environ.get("HW_OUT") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # HW_OUT: dry run into another directory
ROOT_UUID = lambda p: uid("root", p)

# RMI pinout (MEZZ_INTERFACE.md section 2): pin -> signal; GND handled as net "GND"
RMI = {1: "6V5", 2: "6V5", 3: "6V5", 4: "12V", 5: "GND", 6: "GND", 7: "GND", 8: "GND",
       9: "SPI_CS0_N", 10: "SPI_CS1_N", 11: "SPI_MISO", 12: "SPI_MOSI", 13: "SPI_SCLK", 14: "GND",
       15: "GPIO0", 16: "GPIO1", 17: "GPIO2", 18: "GPIO3", 19: "GPIO4", 20: "GPIO5",
       21: "I2C_SCL", 22: "I2C_SDA", 23: "PGOOD", 24: "PRSNT_N", 25: "GND", 26: "GND",
       27: "REF_P", 28: "REF_N", 29: "GND", 30: "GND", 31: "IF1_P", 32: "IF1_N", 33: "GND", 34: "GND",
       35: "IF2_P", 36: "IF2_N", 37: "GND", 38: "GND", 39: "AUX_P", 40: "AUX_N"}
C0402, C0805, R0402 = "Capacitor_SMD:C_0402_1005Metric", "Capacitor_SMD:C_0805_2012Metric", "Resistor_SMD:R_0402_1005Metric"
FB = "Inductor_SMD:L_0805_2012Metric"
HDR = "Connector_PinHeader_2.54mm:PinHeader_2x20_P2.54mm_Vertical"
SOC = "Connector_PinSocket_2.54mm:PinSocket_2x20_P2.54mm_Vertical"
SOIC8 = "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"

def connector(sh, ref, fp, x, y, netfn, value):
    nets = {p: netfn(p, s) for p, s in RMI.items()}
    sh.place("Connector_Generic", "Conn_02x20_Odd_Even", ref, value, fp, x, y, nets)

def r(sh, ref, val, x, y, a, b, rot=None, fp=R0402, **kw):
    """rot None: a shunt (one end on GND or a supply rail) hangs vertically, a series resistor lies horizontally."""
    if rot is None:
        rot = 0 if any(n == "GND" or n.startswith("+") for n in (a, b)) else 90
        if rot == 0 and b.startswith("+"): a, b = b, a          # pull-up: the rail on top, the signal below
    sh.place("Device", "R", ref, val, fp, x, y, {1: a, 2: b}, rot=rot, **kw)
def c(sh, ref, val, x, y, a, b, fp=None, rot=0, dnp=None):
    """case from the value (capcase.py, the README rule); an explicit fp must obey the rule too. dnp defaults to 'DNP' in the value
    (until 2026-11-07 c() had no dnp flag, so capacitors marked DNP only in the value were placed as fitted)"""
    if dnp is None: dnp = "DNP" in val
    if fp is None: fp = capcase.default_fp(val) or C0402
    elif capcase.violation(val, fp): print(f"  CAP CASE RULE: {ref} {val} {fp.split(':')[1]}: {capcase.violation(val, fp)}")      # also printed for hand-owned sheets that are built but not written
    sh.place("Device", "C", ref, val, fp, x, y, {1: a, 2: b}, rot=rot, dnp=dnp)
def fb(sh, ref, x, y, a, b, rot=90):
    sh.place("Device", "FerriteBead", ref, "FB", FB, x, y, {1: a, 2: b}, rot=rot)

SOT235 = "Package_TO_SOT_SMD:SOT-23-5"
LED0603 = "LED_SMD:LED_0603_1608Metric"
SWFP = "Button_Switch_SMD:SW_Push_1P1T_NO_CK_KMR2"

def led(sh, ref, x, y, a, k="GND", colour="LED"):
    sh.place("Device", "LED", ref, colour, LED0603, x, y, {2: a, 1: k}, rot=0)
def buf(sh, ref, x, y, a, y_net, vcc, cref):
    """74LVC1G17 Schmitt buffer (SOT-23-5): pin 2 = A, 4 = Y, 3 = GND, 5 = VCC, 1 = NC."""
    sh.place("74xGxx", "74LVC1G17", ref, "74LVC1G17", SOT235, x, y, {2: a, 4: y_net, 3: "GND", 5: vcc})
    c(sh, cref, "100n", x + 12, y - 14, vcc, "GND")

# ---------------------------------------------------------------- mezzanine RMI sheet (LO / RF)
def mezz_rmi(project, board, pulls, led2_cands, led2_fit=None, led2_what=None, lo_sizes=False, unused=()):
    """lo_sizes: the owner's LO-card sizes (0603 passives, 0805 LEDs, 10k PGOOD pull-up, 2026-11); unused: RMI signals left open (no-connect flag, net RMI_<sig>_NC)"""
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "rmi")], 2, f"{project}/rmi")
    RP, CP, LEDP = ("Resistor_SMD:R_0603_1608Metric", "Capacitor_SMD:C_0603_1608Metric", "LED_SMD:LED_0805_2012Metric") if lo_sizes else (R0402, None, LED0603)
    def r(sh, ref, val, x, y, a, b, rot=None, fp=None, **kw): globals()["r"](sh, ref, val, x, y, a, b, rot=rot, fp=fp or RP, **kw)
    def c(sh, ref, val, x, y, a, b, fp=None, **kw): globals()["c"](sh, ref, val, x, y, a, b, fp=fp or (CP if val == "100n" else None), **kw)
    def led(sh, ref, x, y, a, colour): sh.place("Device", "LED", ref, colour, LEDP, x, y, {2: a, 1: "GND"}, rot=0)
    def buf(sh, ref, x, y, a, y_net, vcc, cref):
        sh.place("74xGxx", "74LVC1G17", ref, "74LVC1G17", SOT235, x, y, {2: a, 4: y_net, 3: "GND", 5: vcc}); c(sh, cref, "100n", x + 12, y - 14, vcc, "GND")
    connector(sh, "J1", HDR, 100, 120, lambda p, s: "GND" if s in ("GND", "PRSNT_N") else {"6V5": "6V5_RMI", "12V": "12V_RMI"}.get(s, f"RMI_{s}_NC" if s in unused else "RMI_" + s), "RMI header (mezzanine, bottom side)")
    sh.note("RMI v0.3 mezzanine header: 2x20, 2.54 mm, male header on the BOTTOM side, pin 1 per silkscreen.\n"
            "Header on the short edge of the 95 x 65 mm outline, centred; 4 x M3 holes 3.5 mm from the corners (MEZZ_INTERFACE.md 1a).\n"
            "Pin 24 PRSNT_N is tied to GND on the mezzanine. Net names: RMI_<signal> exactly as in MEZZ_INTERFACE.md.", 30, 28)
    # power entry: ferrite + bulk on each rail
    fb(sh, "FB1", 200, 60, "6V5_RMI", "+6V5"); c(sh, "C1", "10u/16V", 220, 60, "+6V5", "GND", C0805); c(sh, "C2", "100n", 235, 60, "+6V5", "GND")
    fb(sh, "FB2", 200, 90, "12V_RMI", "+12V"); c(sh, "C3", "10u/25V", 220, 90, "+12V", "GND", "Capacitor_SMD:C_1206_3216Metric"); c(sh, "C4", "100n", 235, 90, "+12V", "GND")
    # the power-symbol rails need a driver for ERC: the rails come in over passive connector pins and ferrites, so flag each
    pwr_flag(sh, 20, "6V5_RMI", 175, 40); pwr_flag(sh, 21, "+6V5", 250, 40); pwr_flag(sh, 22, "12V_RMI", 175, 110); pwr_flag(sh, 23, "+12V", 250, 110)
    # ID EEPROM
    sh.place("Memory_EEPROM", "24LC02", "U1", "24C02-class (ID/cal)", SOIC8, 215, 140,
             {1: "GND", 2: "GND", 3: "GND", 4: "GND", 5: "RMI_I2C_SDA", 6: "RMI_I2C_SCL", 7: "GND", 8: "+3V3"})
    c(sh, "C5", "100n", 255, 140, "+3V3", "GND")
    sh.note("EEPROM: board type byte 0x%s, revision, serial, calibration. A0-A2 and WP to GND (writable). +3V3 comes from the board's own LDO.\n"
            "I2C pull-ups are on the carrier." % ("01" if board == "lo" else "02"), 195, 160)
    # safe-default pulls (set by the mezzanine, MEZZ_INTERFACE.md 3)
    sh.note("Safe-default pulls: pull-ups 4.7k (they must beat the ECP5's 30-150 uA internal pull-down during configuration: >= 2.6 V), pull-downs 100k.\nSee MEZZ_INTERFACE.md section 4 for the function of each GPIO on this board type.", 30, 175)
    y = 190
    for i, (net, d) in enumerate(pulls):
        r(sh, f"R{i + 1}", "4.7k" if d == "up" else "100k", 40 + 50 * i, y, "RMI_" + net, "+3V3" if d == "up" else "GND")
    # status LEDs: D1 = power OK (green), D2 = card dependent (decided later)
    sh.note("Status LEDs (3.3 V, ~1.2 mA each through 1k).\n"
            "D1 green = power OK: RMI_PGOOD (wired-AND of the local power-good outputs, local pull-up R20 so the card also works off the carrier) -> 74LVC1G17 -> LED.\n"
            + ("D2 = card dependent, to be decided: LED2_SRC (100k pull-down) is fed through one of the DNP 0 ohm links R30/R31 (candidates: %s) or from a net you choose, -> 74LVC1G17 -> LED." % " | ".join(led2_cands)
               if led2_fit is None else
               "D2 = %s: %s via R%d (fitted; the other link stays DNP), LED2_SRC 100k pull-down -> 74LVC1G17 -> LED." % (led2_what, led2_cands[led2_fit], 30 + led2_fit)), 30, 222)
    r(sh, "R20", "10k" if lo_sizes else "100k", 40, 250, "RMI_PGOOD", "+3V3")
    buf(sh, "U2", 80, 250, "RMI_PGOOD", "LED1_DRV", "+3V3", "C6")
    r(sh, "R21", "1k", 140, 250, "LED1_DRV", "LED1_A", rot=90)
    led(sh, "D1", 175, 250, "LED1_A", colour="LED green (power OK)")
    r(sh, "R22", "100k", 130, 285, "LED2_SRC", "GND")
    for k, cand in enumerate(led2_cands):
        fit = k == led2_fit
        r(sh, f"R{30 + k}", "0R" if fit else "0R DNP", 45 + 55 * k, 285, cand, "LED2_SRC", rot=90, dnp=not fit)
    buf(sh, "U3", 190, 285, "LED2_SRC", "LED2_DRV", "+3V3", "C7")
    r(sh, "R23", "1k", 250, 285, "LED2_DRV", "LED2_A", rot=90)
    led(sh, "D2", 285, 285, "LED2_A", colour="LED (card dependent)" if led2_fit is None else f"LED ({led2_what})")
    register(project, "rmi", sh, "A3", (f"{project} - RMI interface", "0.2", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- carrier UI sheet (LEDs, reset button)
def carrier_ui(project):
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "ui")], 3, f"{project}/ui")
    sh.note("User interface: 3 status LEDs and a reset button.\n"
            "LED_PWR (green): PG_ALL (wired-AND of all PG/RESET outputs, pull-up to 3V3_AON on the power sheet) -> 74LVC1G17 on 3V3_AON -> 1k -> LED, so it is on only when every rail is good.\n"
            "LED_USR0 / LED_USR1: driven by FPGA outputs FPGA_LED0 / FPGA_LED1 (3.3 V LVCMOS assumed: check the i9 bank voltage) through 1k; high = on.\n"
            "Reset button: pulls BTN_RESET_N low; 10k pull-up to +3V3_D, 100 nF debounce, 1k series to the FPGA input FPGA_BTN_RESET_N (the gateware decides what it resets). "
            "DNP 0 ohm link R507 can also pull the AD9508 RESET (active low, re-reads the straps) via net AD9508_RESET_N; the i9 module has no reset or PROGRAMN pin on the SODIMM (JTAG or power cycle only).\n"
            "The RJ45 magjack keeps its own link/activity LEDs.", 15, 15)
    buf(sh, "U500", 40, 80, "PG_ALL", "LEDPWR_DRV", "+3V3_AON", "C501")
    r(sh, "R501", "1k", 100, 80, "LEDPWR_DRV", "LEDPWR_A", rot=90)
    led(sh, "D501", 135, 80, "LEDPWR_A", colour="LED green (power OK)")
    r(sh, "R503", "1k", 40, 130, "FPGA_LED0", "LED0_A", rot=90); led(sh, "D502", 75, 130, "LED0_A", colour="LED (FPGA user 0)")
    r(sh, "R504", "1k", 40, 165, "FPGA_LED1", "LED1_A", rot=90); led(sh, "D503", 75, 165, "LED1_A", colour="LED (FPGA user 1)")
    sh.place("Switch", "SW_Push", "SW501", "RESET", SWFP, 60, 225, {1: "BTN_RESET_N", 2: "GND"}, rot=0)
    r(sh, "R505", "10k", 110, 225, "BTN_RESET_N", "+3V3_D", rot=90)
    c(sh, "C502", "100n", 150, 225, "BTN_RESET_N", "GND")
    r(sh, "R506", "1k", 190, 225, "BTN_RESET_N", "FPGA_BTN_RESET_N", rot=90)
    r(sh, "R507", "0R DNP", 230, 225, "BTN_RESET_N", "AD9508_RESET_N", rot=90, dnp=True)
    register(project, "ui", sh, "A3", (f"{project} - status LEDs and reset", "0.1", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- carrier slot sheet (one file, instantiated three times at the top level)
# FROZEN (noted 2026-12-03): the carrier generator code below predates carrier rev 0.4.22 (2026-10-22) and is NOT the current design.
# The carrier sheets are hand-owned (HAND_OWNED / HAND_ROOT) and never written from here. Current slot roles: J1 = RF1, J2 = RF2,
# J3 = LO, 100 MHz REF on J3 only (AD9508 OUT0, rev 0.4.29); AFE: ch7/ch6 <- J1 IF1/IF2, ch5/ch4 <- J2, ch3/ch2 <- J3, ch1/ch8 U.FL tests.
# Reference: hw/radar_carrier/*.kicad_sch and design/CARRIER_DESIGN_INPUT.md. The notes, net names (J1_REF) and AFE mapping here are stale.
SLOT_NAMES = {1: "LO", 2: "RF1", 3: "RF2"}
SLOT_SER = ["SPI_SCLK", "SPI_MOSI", "SPI_MISO", "SPI_CS0_N", "SPI_CS1_N", "GPIO0", "GPIO1", "GPIO2", "GPIO3", "GPIO4", "GPIO5"]   # behind the 33 ohm series resistors
SLOT_DIRECT = ["I2C_SCL", "I2C_SDA", "PGOOD", "PRSNT_N"]                  # straight to the FPGA (pull-up only)
SLOT_IF = ["IF1_P", "IF1_N", "IF2_P", "IF2_N"]
def carrier_slot(project):
    """One RMI socket with its power filters, series resistors and pull-ups. Refs contain %K (the slot number): R%K01 -> R101, R201, R301, so the
    references are the ones of the former flat slots sheet. Everything that leaves the sheet is a scalar hierarchical pin (a reused sheet cannot
    expose a J1{RMI}-style group bus: KiCad matches group-bus members by their prefixed names); the root sheet draws the J1/J2/J3 buses from them.
    The per-slot rails SLOT_6V5 / SLOT_12V are net labels, not power symbols (a power symbol is global and would join the three slots)."""
    root = ROOT_UUID(project)
    inst = [dict(k=k, path=f"/{root}/{uid('sheet', f'slot_J{k}')}", pwr=70 + k) for k in (1, 2, 3)]
    sh = Sheet(project, root, [uid("sheet", "slot_J1")], 2, f"{project}/slot", instances=inst)
    sh.hier_nets = set(SLOT_SER) | set(SLOT_DIRECT) | set(SLOT_IF) | {"REF_P", "REF_N", "IN_6V5", "IN_12V"}
    sh.note("One RMI socket (female 2x20, 2.54 mm), used three times at the top level: J1 = LO (centre), J2 = RF1, J3 = RF2 (design/CARRIER_DESIGN_INPUT.md section 5, MEZZ_INTERFACE.md 1a).\n"
            "Socket nets are SOC_<signal>; the FPGA-side nets (hierarchical pins) are <signal>, behind 33 ohm series resistors for outputs/bidirectionals. Pins: 11 series signals, I2C_SCL/SDA, PGOOD, PRSNT_N, IF1/IF2 P/N and REF_P/N.\n"
            "REF_P/N is wired only on J1 (the LO slot): the top level leaves it unconnected (no-connect flag) on J2 and J3. AUX_P/N are unused.\n"
            "The rails enter through the hierarchical pins IN_6V5 / IN_12V (the root sheet joins them to +6V5 / +12V with power symbols).\n"
            "Per slot: ferrite + 10 uF on 6V5, ferrite + 10 uH + 10 uF + 47 uF damping electrolytic on 12V (the mezzanine makes its own 10 V op-amp rail from it), I2C pull-ups, PGOOD/PRSNT_N pull-ups. Nothing is shared between slots except the +6V5 / +12V / +3V3_D rails.\n"
            "Edit this sheet once: the change applies to all three slots (references R1xx / R2xx / R3xx per instance).", 20, 15)
    def net(p_, s_):
        if s_ == "GND": return "GND"
        if s_ in ("6V5", "12V"): return f"SLOT_{s_}"
        if s_ in ("AUX_P", "AUX_N"): return f"{s_}_NC"                       # unused on this carrier
        if s_ in SLOT_SER: return f"SOC_{s_}"
        return s_                                                           # direct signals, IF pairs, REF_P/N: leave the sheet as they are
    connector(sh, "J%K", SOC, 50, 105, net, "RMI socket")
    x0 = 20
    fb(sh, "FB%K1", x0 + 80, 50, "IN_6V5", "SLOT_6V5"); c(sh, "C%K1", "10u/16V", x0 + 100, 50, "SLOT_6V5", "GND", C0805)
    # 12 V to the mezzanine (op-amp rails): bead (HF) + 10 uH + 10 uF/50 V 1210 + 47 uF/35 V electrolytic that damps the LC (Middlebrook: Cd >= 4 C, ESR ~ sqrt(L/C))
    fb(sh, "FB%K2", x0 + 68, 75, "IN_12V", "SLOT_12V_B")
    sh.place("Device", "L", "L%K1", "10u", "Inductor_SMD:L_1210_3225Metric", x0 + 86, 75, {1: "SLOT_12V_B", 2: "SLOT_12V"}, rot=90,
             fields={"Spec": "Isat >= 0.3 A, DCR <= 0.5 ohm, SRF >= 30 MHz (UNVERIFIED part choice)"})
    c(sh, "C%K2", "10u/50V", x0 + 104, 75, "SLOT_12V", "GND", C1210)
    sh.place("Device", "C_Polarized", "C%K3", "47u/35V", "Capacitor_THT:CP_Radial_D6.3mm_P2.50mm", x0 + 122, 75, {1: "SLOT_12V", 2: "GND"})
    for i, s_ in enumerate(SLOT_SER):
        r(sh, f"R%K{i + 1:02d}", "33", x0 + 100, 110 + 7.5 * i, f"SOC_{s_}", s_, rot=90)
    for j, (ref, val, sig) in enumerate([("R%K20", "4.7k", "I2C_SCL"), ("R%K21", "4.7k", "I2C_SDA"), ("R%K22", "10k", "PGOOD"), ("R%K23", "10k", "PRSNT_N")]):
        r(sh, ref, val, x0 + 50 + 20 * j, 240, sig, "+3V3_D")
    register(project, "slot", sh, "A2", (f"{project} - RMI slot (x3)", "0.2", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- carrier FPGA sheet (i9 SODIMM)
def carrier_fpga(project):
    import i9data
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "fpga")], 7, f"{project}/fpga")
    rows, assign = i9data.load_map(), i9data.load_assign()
    ser = {"SPI_SCLK", "SPI_MOSI", "SPI_MISO", "SPI_CS0_N", "SPI_CS1_N", "GPIO0", "GPIO1", "GPIO2", "GPIO3", "GPIO4", "GPIO5"}
    ren = {"LED_USR0": "FPGA_LED0", "LED_USR1": "FPGA_LED1", "BTN_RESET_N": "FPGA_BTN_RESET_N"}
    def net(n):
        for j in ("J1", "J2", "J3"):
            if n.startswith(j + "_") and n[3:] in ser: return n + "_F"
        return ren.get(n, n)
    nets = {}
    for pin in range(1, 201):
        if pin in i9data.GND: nets[pin] = "GND"
        elif pin in i9data.V5: nets[pin] = "+5V0"
        elif pin in i9data.ETH: nets[pin] = i9data.ETH[pin]
        elif pin in assign: nets[pin] = net(assign[pin])
        elif pin in rows: nets[pin] = f"I9_P{pin}_UNUSED"
    sh.note("Colorlight i9 (v7.x) on the SODIMM-200 socket (TE 1473149-4). Pin assignment: design/I9_SODIMM_ASSIGN.md (generated by hw/tools/gen_sodimm_assign.py); this sheet is generated from it.\n"
            "Pin names are the ECP5 ball and bank. Slot signals Jn.<signal> come from the slot sheets (33 ohm series for the 11 outputs/bidirectionals; I2C/PGOOD/PRSNT_N go straight to the FPGA) over the Jn{RMI} buses on the root sheet. AFE_* LVDS pairs run to the AFE5801 (on-chip 100 ohm DIFFRESISTOR, no external termination).\n"
            "SYSCLK25_P/N = AD9508 25 MHz LVDS. FPGA_LED0/1, FPGA_BTN_RESET_N, PG_ALL: ui and power sheets. SYNC_TPS / SYNC_6V5: 2.000 MHz buck sync (buffers on the power sheet). ETH1_* / ETH2_*: MDI pairs to the magjacks (pairs 2 and 4: N listed before P on the pins).\n"
            "I9_Pn_UNUSED = spare/avoided pins (bank 8 configuration pins, pin 41 = module LED). every GND and 5V pin is drawn and labelled; +5V0 = BUCK_5V0 after its LC filter.\n"
            "Socket footprint = vendor TE 1473149-4 (lib/radar.pretty). TODO: RJ45 magjack(s), FT2232H USB-JTAG/UART (J27 TCK, J31 TMS, J32 TDI, J30 TDO pads on the module, 3.3 V assumed), UART_TX/RX.", 20, 20)
    nets.update({"MP1": "GND", "MP2": "GND"})
    sh.place("radar", "i9_SODIMM200", "J10", "Colorlight i9", "", 300, 450, nets, text_off=((-10, -140), (-10, -144)))
    register(project, "fpga", sh, "A0", (f"{project} - i9 SODIMM", "0.1", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- carrier USB-JTAG/UART sheet (FT2232H)
def carrier_usb(project):
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "usb")], 8, f"{project}/usb")
    sh.note("USB-C -> FT2232HL (self-powered, VBUS not used for power) -> channel A = MPSSE JTAG (ADBUS0 TCK, 1 TDI, 2 TDO, 3 TMS), channel B = UART to the i9 (BDBUS0 TXD -> UART_RX, BDBUS1 RXD <- UART_TX, nets of the fpga sheet).\n"
            "Supplies: VCCIO and VREGIN from +3V3_D, VPHY/VPLL from +3V3_D through a ferrite (FT_3V3A), VCORE from the internal 1.8 V regulator (FT_1V8). 12 MHz crystal, UART activity LED D60 (single-LED configuration of the FT2232H datasheet: VCCIO -> LED -> 220 R -> RXLED# pin 54 and TXLED# pin 55 tied together), 93LC46B EEPROM (USB descriptors; per the FT2232H datasheet EEDATA goes straight to DI and through 2k2 to DO, with 10k pull-ups to +3V3_D on DO, EECS and EECLK), REF 12k 1 %. USBLC6-2SC6 on D+/D-/VBUS. CC1/CC2 5k1 (device only).\n"
            "JTAG goes to the module pads J27 TCK / J31 TMS / J32 TDI / J30 TDO (through-hole, accessible from the carrier side) via a pogo-pin landing J62 (placeholder: 1x4 plated holes at 2.54 mm, order TDO J30, TDI J32, TMS J31, TCK J27 as seen from above with the connector at the bottom; the module's pads are 4 in a row at 2.54 mm, about 9.1 / 11.6 / 14.2 / 16.8 mm from the module's left edge, ~2 mm from the far edge, i.e. 13.5 / 11.0 / 8.4 / 5.8 mm left of the module's mounting hole and ~14 mm toward the far edge from it (estimated from a photo: correct from the real board). Use stock PinHeader_1x04 as a stand-in, replace with the pogo-pin footprint) and a DNP 1x6 2.54 mm Digilent-style header J61 (1 VREF = +3V3_D, 2 GND, 3 TCK, 4 TDO, 5 TDI, 6 TMS) for an external probe (if used, hold the FT2232H in reset: external probe and FT drive the same nets). 47 ohm series in every JTAG line. JTAG level = +3V3_D (module bank VCCIO assumed 3.3 V).\n"
            "Checks to make: crystal load capacitance (18 pF assumed for a 12 MHz CL 10 pF part), FT2232H reset behaviour (10k pull-up). (USB-C: stock GCT USB4105 footprint pad names verified against the symbol, 17/17 match.)", 20, 20)
    P = "+3V3_D"
    nets = {}
    gnd = (1, 5, 10, 11, 15, 25, 35, 47, 51)
    for n in gnd: nets[n] = "GND"
    for n in (20, 31, 42, 56, 50): nets[n] = P
    nets.update({4: "FT_3V3A", 9: "FT_3V3A", 49: "FT_1V8", 12: "FT_1V8", 37: "FT_1V8", 64: "FT_1V8",
                 2: "FT_OSCI", 3: "FT_OSCO", 6: "FT_REF", 7: "USB_DM", 8: "USB_DP", 13: "GND", 14: "FT_RESET_N",
                 16: "FT_TCK", 17: "FT_TDI", 18: "FT_TDO", 19: "FT_TMS", 38: "FT_UART_TXD", 39: "FT_UART_RXD",
                 61: "FT_EEDATA", 62: "FT_EECLK", 63: "FT_EECS",
                 54: "FT_UART_LED_K", 55: "FT_UART_LED_K"})                 # BCBUS3 = RXLED#, BCBUS4 = TXLED# (UART mode, channel B), tied: single LED, datasheet figure 4.22
    used = set(nets)
    names = {21: "ADBUS4", 22: "ADBUS5", 23: "ADBUS6", 24: "ADBUS7", 26: "ACBUS0", 27: "ACBUS1", 28: "ACBUS2", 29: "ACBUS3", 30: "ACBUS4",
             32: "ACBUS5", 33: "ACBUS6", 34: "ACBUS7", 36: "SUSPEND_N", 40: "BDBUS2", 41: "BDBUS3", 43: "BDBUS4", 44: "BDBUS5", 45: "BDBUS6", 46: "BDBUS7",
             48: "BCBUS0", 52: "BCBUS1", 53: "BCBUS2", 57: "BCBUS5", 58: "BCBUS6", 59: "BCBUS7", 60: "PWREN_N"}
    for n, nm in names.items(): nets[n] = f"FT_{nm}_NC"
    assert len(nets) == 64, len(nets)
    sh.place("Interface_USB", "FT2232HL", "U60", "FT2232HL", "Package_QFP:LQFP-64_10x10mm_P0.5mm", 150, 150, nets)
    # supply decoupling
    x = 230; y = 60
    fb(sh, "FB60", x, y, P, "FT_3V3A"); c(sh, "C60", "4u7", x + 20, y, "FT_3V3A", "GND"); c(sh, "C61", "100n", x + 35, y, "FT_3V3A", "GND")
    for i, (n, v) in enumerate([("C62", "100n"), ("C63", "100n"), ("C64", "100n"), ("C65", "100n")]):
        c(sh, n, v, x + 15 * i, y + 20, P, "GND")
    c(sh, "C66", "4u7", x + 65, y + 20, P, "GND")
    c(sh, "C67", "100n", x, y + 48, "FT_1V8", "GND"); c(sh, "C68", "100n", x + 15, y + 48, "FT_1V8", "GND"); c(sh, "C69", "4u7", x + 30, y + 48, "FT_1V8", "GND")
    # reference, reset, clock
    r(sh, "R60", "12k 1%", x, y + 76, "FT_REF", "GND"); r(sh, "R61", "10k", x + 20, y + 76, P, "FT_RESET_N")
    sh.place("Device", "Crystal_GND24", "Y60", "12 MHz", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm", x + 60, y + 100, {1: "FT_OSCI", 2: "GND", 3: "FT_OSCO", 4: "GND"})
    pwr_flag(sh, 90, "FT_3V3A", 330, 60)
    c(sh, "C70", "18p", x + 35, y + 118, "FT_OSCI", "GND"); c(sh, "C71", "18p", x + 85, y + 118, "FT_OSCO", "GND")
    # EEPROM
    sh.place("Memory_EEPROM", "93CxxB", "U61", "93LC46B-I/SN", SOIC8, x + 110, y + 20,
             {1: "FT_EECS", 2: "FT_EECLK", 3: "FT_EEDATA", 4: "FT_EEDO", 5: "GND", 8: P})
    r(sh, "R62", "2k2", x + 110, y + 50, "FT_EEDATA", "FT_EEDO"); c(sh, "C72", "100n", x + 95, y + 55, P, "GND")
    r(sh, "R75", "10k", x + 90, y + 82, "FT_EECS", P); r(sh, "R76", "10k", x + 105, y + 82, "FT_EECLK", P); r(sh, "R77", "10k", x + 120, y + 82, "FT_EEDO", P)    # FT2232H datasheet sample circuit
    # channel B (UART) activity LED, single-LED configuration (FT2232H datasheet figure 4.22): VCCIO -> LED -> 220 R -> RXLED# and TXLED# tied together
    led(sh, "D60", x + 60, y + 235, P, "FT_UART_LED_A", colour="LED (UART activity)")
    r(sh, "R78", "220", x + 100, y + 235, "FT_UART_LED_A", "FT_UART_LED_K", rot=90)
    # USB-C + ESD
    sh.place("Connector", "USB_C_Receptacle_USB2.0_16P", "J60", "USB-C", "Connector_USB:USB_C_Receptacle_GCT_USB4105-xx-A_16P_TopMnt_Horizontal", x + 200, y + 40,
             {"A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "A4": "USB_VBUS", "A9": "USB_VBUS", "B4": "USB_VBUS", "B9": "USB_VBUS",
              "A5": "USB_CC1", "B5": "USB_CC2", "A6": "USB_DP_C", "B6": "USB_DP_C", "A7": "USB_DM_C", "B7": "USB_DM_C",
              "A8": "USB_SBU1_NC", "B8": "USB_SBU2_NC", "SH": "USB_SHIELD"})
    r(sh, "R63", "5k1", x + 150, y + 90, "USB_CC1", "GND"); r(sh, "R64", "5k1", x + 165, y + 90, "USB_CC2", "GND")
    sh.place("Power_Protection", "USBLC6-2SC6", "U62", "USBLC6-2SC6", "Package_TO_SOT_SMD:SOT-23-6", x + 150, y + 40,
             {1: "USB_DP_C", 6: "USB_DP", 3: "USB_DM_C", 4: "USB_DM", 5: "USB_VBUS", 2: "GND"})
    c(sh, "C73", "4u7", x + 185, y + 90, "USB_VBUS", "GND"); r(sh, "R65", "1M", x + 200, y + 90, "USB_SHIELD", "GND"); c(sh, "C74", "4n7", x + 215, y + 90, "USB_SHIELD", "GND")
    # JTAG series resistors, module pogo landing, external header
    for i, (a, b) in enumerate([("FT_TCK", "JTAG_TCK"), ("FT_TDI", "JTAG_TDI"), ("FT_TMS", "JTAG_TMS"), ("JTAG_TDO", "FT_TDO")]):
        r(sh, f"R{66 + i}", "47", x + 25 * i, y + 160, a, b, rot=0)          # series, in a row: vertical, the labels run up and down
    sh.place("Connector_Generic", "Conn_01x04", "J62", "JTAG pogo landing (module J30 TDO, J32 TDI, J31 TMS, J27 TCK)", "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical", x + 130, y + 150,
             {1: "JTAG_TDO", 2: "JTAG_TDI", 3: "JTAG_TMS", 4: "JTAG_TCK"})
    # Digilent 6-pin JTAG order (JTAG-HS2 reference manual, Figure 1; owner decision 2026-11-01, was a Cortex-10 2x5 1.27 mm)
    sh.place("Connector_Generic", "Conn_01x06", "J61", "JTAG 1x6 2.54 mm Digilent (DNP)", "Connector_PinHeader_2.54mm:PinHeader_1x06_P2.54mm_Vertical", x + 190, y + 170,
             {1: P, 2: "GND", 3: "JTAG_TCK", 4: "JTAG_TDO", 5: "JTAG_TDI", 6: "JTAG_TMS"}, dnp=True)
    # UART to the i9 (100 ohm series, FPGA nets from the fpga sheet)
    r(sh, "R70", "100", x, y + 210, "FT_UART_TXD", "UART_RX", rot=0); r(sh, "R71", "100", x + 25, y + 210, "UART_TX", "FT_UART_RXD", rot=0)
    register(project, "usb", sh, "A2", (f"{project} - USB-JTAG/UART", "0.1", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- carrier Ethernet sheet (magjacks)
def carrier_eth(project):
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "eth")], 9, f"{project}/eth")
    sh.note("Two RJMG201K21120FR magjacks (Amphenol, 1 port each). J20 = i9 PHY1 (ETH1_*), fitted. J21 = PHY2 (ETH2_*), DNP footprint for a second link (carrier-to-carrier or host). The module has no magnetics: the magjack provides them.\n"
            "Each MDI pair is wired by net name (module pairs 2 and 4 list N before P on the SODIMM pins; the net names are already correct): TDk+ <- ETHn_kP, TDk- <- ETHn_kN.\n"
            "The jack has ONE common centre-tap pin TCT. Default: 100 nF to GND only, supply links DNP. This matches the Colorlight i5 reference (github.com/kazkojima/colorlight-i5-tips/i5ether, same Broadcom B50612D): each PHY-side centre tap goes through 0.1 uF to GND with no supply; the cable side has 75 ohm + 1 nF to Earth per pair and 4.7 nF GND-Earth. Our jack has no cable-side centre-tap pins (termination, if any, is inside: check the Amphenol datasheet). The DNP 0 ohm links to +3V3_D / external bias are kept only as a fallback.\nPin P1 (GND) goes to GND, the two shield pins to ETHn_SHIELD, which is tied to GND through 1 M || 1 nF (chassis connection, to be reviewed against the Amphenol drawing). The jack LEDs (green, K/A pins) are driven by FPGA pins ETHn_LED0/1 through 330 ohm (status from MDIO, gateware).", 20, 20)
    for k, (ref, x0, dnp) in enumerate([("J20", 60, False), ("J21", 200, True)], start=1):
        e = f"ETH{k}"
        nets = {"P1": "GND", "P6": f"{e}_CT", "MH1": f"{e}_SHIELD", "MH2": f"{e}_SHIELD",
                "L1": "GND", "L2": f"{e}_LED0_A", "L3": "GND", "L4": f"{e}_LED1_A"}
        nets.update({"P2": f"{e}_1P", "P3": f"{e}_1N", "P4": f"{e}_2P", "P5": f"{e}_2N",
                     "P7": f"{e}_3P", "P8": f"{e}_3N", "P9": f"{e}_4P", "P10": f"{e}_4N"})
        sh.place("radar", "RJMG201K21120FR", ref, "RJMG201K21120FR", "radar:Amphenol_RJMG201K21120FR", x0, 100, nets, dnp=dnp, text_off=((-10, -25), (-10, -28)))
        b = 70 if k == 1 else 71
        c(sh, f"C{b}0", "100n", x0 + 60, 60, f"{e}_CT", "GND")
        r(sh, f"R{b}0", "0R DNP", x0 + 60, 90, f"{e}_CT", "+3V3_D", dnp=True)
        r(sh, f"R{b}1", "0R DNP", x0 + 60, 115, f"{e}_CT", f"{e}_CT_EXT", dnp=True)
        r(sh, f"R{b}2", "1M", x0 + 60, 145, f"{e}_SHIELD", "GND"); c(sh, f"C{b}1", "1n/2kV", x0 + 80, 145, f"{e}_SHIELD", "GND", "Capacitor_SMD:C_1206_3216Metric")
        for i in (0, 1):
            r(sh, f"R{b}{3 + i}", "330", x0 + 60, 170 + 18 * i, f"{e}_LED{i}", f"{e}_LED{i}_A")
    register(project, "eth", sh, "A3", (f"{project} - Ethernet magjacks", "0.1", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- carrier power sheet, part 1 (12 V in, eFuse/bypass, LM53603 6V5)
C1206 = "Capacitor_SMD:C_1206_3216Metric"; C1210 = "Capacitor_SMD:C_1210_3225Metric"; R1206 = "Resistor_SMD:R_1206_3216Metric"
def pwr_flag(sh, n, net, x, y):
    sh.place("power", "PWR_FLAG", f"#FLG{n:02d}" if isinstance(n, int) else f"#FLG{n}", "PWR_FLAG", "", x, y, {1: net})

def carrier_power(project):
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "power")], 4, f"{project}/power")
    sh.note("POWER: 12 V input, eFuse / bypass, LM53603 6V5 buck, TPS7A4700 3V3_AON, three TPS62913 bucks, TPS7A94 / TPS7A20 LDOs (design/CARRIER_DESIGN_INPUT.md section 3).\n"
            "TPS62913 (S-CONF 4.87k: 2.2 MHz, sync 1.9-2.42 MHz, EN/SYNC from the shared BUCK_SYNC net: 74LVC1G07 + 2k2 pull-up to +3V3_AON): L 2.2 uH (2.2 MHz allows only 2.2 uH), first stage output caps 47 uF + 2 x 22 uF (3 x 22 uF at 2.4 V), VO sensed after the inductor, second-stage ferrite + 3 x 22 uF (2 x 22 uF at 2.4 V), FB divider from the second-stage node (R2 4.87k, R1 25.5k / 18.2k / 9.76k = 4.99 / 3.79 / 2.40 V), NR/SS 470 nF, 0 ohm link in every rail. tON(min) at 2.0 MHz and 15 V in (OVLO) is ~84 ns for 2.4 V: above the 70 ns limit.\n"
            "TPS7A94: output set by RNR/SS (150 uA x R: 22.1k = 3.3 V, 12.0k = 1.8 V), CNR/SS 4.7 uF, FB_PG divider with parallel resistance < 12.5k (keeps 100 % current limit) giving PG at ~90 %, EN_UV tied to IN (no UVLO divider). TPS7A4700 3V3_AON: 1.4 V + 1.6 + 0.2 + 0.1 strapped to GND. TPS7A20 3.3 V_D: TPS7A2033PDBVR.\n"
            "Bench build: fit the bypass links R805/R806 and NOT the eFuse U80 or its dividers (all DNP here). Without the eFuse there is no reverse-polarity, OV, inrush or current-limit protection: use a current-limited bench supply.\n"
            "eFuse values: UVLO 9.0 V (649k/100k), OVLO 15.4 V (215k/18.2k), ILM 1.65k = 2.03 A, dVdt 470 pF (about 4 V/ms: ~0.2 A inrush into ~50 uF), ITIMER open. FLT (open drain) joins PG_ALL. TVS SMBJ15A: standoff 15 V, clamps ~24 V (eFuse abs max 28 V).\n"
            "LM53603 at 6.5 V: RFBT 100k / RFBB 18.2k (6.49 V), L 4.7 uH, 3 x 22 uF X7R 25 V, CFF 120 pF (tune), CBOOT 0.47 uF, VCC 4.7 uF, BIAS via 3.3 ohm from the output, FPWM tied to VCC, SYNC from FPGA SYNC_6V5 via a 74LVC1G17 on 3V3_AON with a pull-down. TI does not guarantee some specs above 6 V out: measure on the first board.", 20, 20)
    # input
    sh.place("Connector", "Barrel_Jack", "J80", "Barrel jack 5.5/2.1", "Connector_BarrelJack:BarrelJack_Horizontal", 40, 100, {1: "12V_RAW", 2: "GND"})
    sh.place("Connector", "Screw_Terminal_01x02", "J81", "12 V screw terminal", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal", 40, 130, {1: "12V_RAW", 2: "GND"})
    sh.place("Device", "D_Zener", "D80", "SMBJ15A", "Diode_SMD:D_SMB", 80, 100, {1: "12V_RAW", 2: "GND"}, rot=0)
    sh.place("Device", "C_Polarized", "C800", "100u/25V", "Capacitor_THT:CP_Radial_D8.0mm_P3.50mm", 100, 100, {1: "12V_RAW", 2: "GND"})
    c(sh, "C801", "10u/25V", 120, 100, "12V_RAW", "GND", C1206)
    pwr_flag(sh, 1, "12V_RAW", 70, 70); pwr_flag(sh, 2, "GND", 90, 70)
    # eFuse (DNP on the bench) + bypass
    sh.place("radar", "TPS259470A", "U80", "TPS259470ARPWR", "radar:TI_RPW0010A_VQFN-HR-10", 200, 110,
             {1: "EFUSE_EN", 2: "EFUSE_OVLO", 3: "EFUSE_AUXOFF_NC", 4: "PG_ALL", 5: "12V_RAW", 6: "12V_PROT", 7: "EFUSE_DVDT", 9: "EFUSE_ILM", 10: "EFUSE_ITIMER", 8: "GND"}, dnp=True)
    # the UVLO / OVLO dividers are vertical chains (top net above, GND below): a row of horizontal parts cannot hold their labels
    for i, (top, mid, rt, rb, vt, vb) in enumerate([("R800", "EFUSE_EN", "R801", "100k", "649k", "EFUSE_EN"), ("R802", "EFUSE_OVLO", "R803", "18.2k", "215k", "EFUSE_OVLO")]):
        r(sh, top, vt + " DNP", 150 + 25 * i, 150, "12V_RAW", mid, rot=0, dnp=True)
        r(sh, rt, rb + " DNP", 150 + 25 * i, 160.02, mid, "GND", rot=0, dnp=True)
    r(sh, "R804", "1.65k DNP", 200, 160.02, "EFUSE_ILM", "GND", dnp=True)
    c(sh, "C802", "470p DNP", 150, 195, "EFUSE_DVDT", "GND"); c(sh, "C803", "2n2 DNP", 175, 195, "EFUSE_ITIMER", "GND"); c(sh, "C804", "100n DNP", 200, 195, "12V_RAW", "GND")
    r(sh, "R805", "0R 3A", 230, 150, "12V_RAW", "12V_PROT", fp=R1206, rot=0); r(sh, "R806", "0R 3A", 250, 150, "12V_RAW", "12V_PROT", fp=R1206, rot=0)
    # LM53603 6V5 buck
    nets = {12: "12V_PROT", 11: "LM_EN", 6: "LM_SYNC", 7: "LM_VCC", 1: "LM_SW", 3: "LM_CBOOT", 4: "LM_VCC", 5: "LM_BIAS", 9: "LM_FB", 8: "PG_ALL",
            10: "GND", 15: "GND", 17: "GND"}
    sh.place("radar", "LM53603", "U81", "LM53603AMPWP", "radar:TI_PWP0016D_HTSSOP-16-1EP", 100, 260, nets)
    c(sh, "C810", "10u/25V", 40, 230, "12V_PROT", "GND", C1206); c(sh, "C811", "10u/25V", 55, 230, "12V_PROT", "GND", C1206); c(sh, "C812", "100n", 70, 230, "12V_PROT", "GND")
    r(sh, "R810", "100k", 40, 260, "12V_PROT", "LM_EN")
    sh.place("Device", "L", "L80", "4.7u Isat>=4A", "Inductor_SMD:L_Bourns_SRP7028A_7.3x6.6mm", 160, 260, {1: "LM_SW", 2: "6V5_OUT"})
    c(sh, "C813", "470n/16V", 160, 285, "LM_CBOOT", "LM_SW"); c(sh, "C814", "4u7/10V", 40, 290, "LM_VCC", "GND", C0805)
    r(sh, "R811", "3.3", 40, 315, "6V5_OUT", "LM_BIAS"); c(sh, "C815", "1u/16V", 55, 315, "LM_BIAS", "GND")
    r(sh, "R812", "100k", 40, 340, "6V5_OUT", "LM_FB"); r(sh, "R813", "18.2k", 55, 340, "LM_FB", "GND"); c(sh, "C816", "120p", 70, 340, "6V5_OUT", "LM_FB")
    for i, ref in enumerate(("C817", "C818", "C819")): c(sh, ref, "22u/25V", 200 + 15 * i, 285, "6V5_OUT", "GND", C1210)
    fb(sh, "FB80", 260, 260, "6V5_OUT", "+6V5"); c(sh, "C820", "22u/25V", 280, 285, "+6V5", "GND", C1210); c(sh, "C821", "100n", 295, 285, "+6V5", "GND")
    pwr_flag(sh, 4, "+6V5", 300, 260); pwr_flag(sh, 5, "LM_BIAS", 20, 315)
    r(sh, "R814", "100k", 75, 380, "LM_SYNC", "GND"); buf(sh, "U82", 130, 380, "SYNC_6V5", "LM_SYNC", "+3V3_AON", "C822")
    r(sh, "R815", "100k", 190, 380, "PG_ALL", "+3V3_AON")
    r(sh, "R816", "0R", 230, 380, "12V_PROT", "+12V", fp=R1206)   # slot 12 V rail (current link)
    # ---- part 2: 3V3_AON, TPS62913 bucks, LDOs
    sh.retype("Regulator_Switching", "TPS62913", {"5": "open_collector"})   # PG is open drain (the stock symbol says output)
    cnt = {"C": 830, "R": 840, "FB": 81, "L": 81}
    def nx(k):
        cnt[k] += 1; return f"{k}{cnt[k]}"
    FBP = "Inductor_SMD:L_0603_1608Metric"
    # 3V3_AON: TPS7A4700, ANY-OUT 1.4 + 1.6 + 0.2 + 0.1 = 3.3 V
    nets = {15: "+6V5", 13: "+6V5", 14: "AON_NR", 1: "+3V3_AON", 3: "+3V3_AON", 7: "GND", 8: "GND", 11: "GND", 12: "GND",
            10: "AON_0P4V_NC", 9: "AON_0P8V_NC", 6: "AON_3P2V_NC", 5: "AON_6P4V1_NC", 4: "AON_6P4V2_NC"}
    sh.place("radar", "TPS7A4700", "U83", "TPS7A4700RGWR", "Package_DFN_QFN:Texas_RGW0020A_VQFN-20-1EP_5x5mm_P0.65mm_EP3.15x3.15mm", 400, 70, nets)
    c(sh, nx("C"), "10u/16V", 360, 100, "+6V5", "GND", C0805); c(sh, nx("C"), "47u/10V", 440, 100, "+3V3_AON", "GND", C1210)
    c(sh, nx("C"), "1u", 385, 100, "AON_NR", "GND"); c(sh, nx("C"), "100n", 455, 100, "+3V3_AON", "GND")
    # EN/SYNC buffer for the three bucks
    sh.place("74xGxx", "74LVC1G07", "U88", "74LVC1G07", SOT235, 520, 70, {2: "SYNC_TPS", 4: "BUCK_SYNC", 3: "GND", 5: "+3V3_AON"})
    c(sh, nx("C"), "100n", 545, 50, "+3V3_AON", "GND"); r(sh, nx("R"), "2k2", 560, 90, "BUCK_SYNC", "+3V3_AON")
    # TPS62913 bucks: (tag, rail, R1 top of FB divider, extra output cap on first stage, second-stage caps)
    bucks = [("B5", "+5V0", "25.5k", True, 3), ("B3", "+3V8", "18.2k", True, 3), ("B2", "+2V4", "9.76k", False, 2)]
    for i, (t, rail, r1, big, ncf) in enumerate(bucks):
        y0 = 160 + 140 * i
        nets = {1: "BUCK_SYNC", 2: f"{t}_SW", 3: f"{t}_VO", 4: "GND", 5: "PG_ALL", 6: "12V_PROT", 7: "GND", 8: f"{t}_NRSS", 9: f"{t}_FB", 10: f"{t}_SCONF"}
        n = 10 * i
        sh.place("Regulator_Switching", "TPS62913", f"U{84 + i}", "TPS62913RPUR", "Package_DFN_QFN:Texas_RPU0010A_VQFN-HR-10_2x2mm_P0.5mm", 400, y0, nets)
        c(sh, nx("C"), "10u/25V", 350, y0 - 25, "12V_PROT", "GND", C1206); c(sh, nx("C"), "10u/25V", 365, y0 - 25, "12V_PROT", "GND", C1206)
        c(sh, nx("C"), "2n2", 380, y0 - 25, "12V_PROT", "GND")
        r(sh, nx("R"), "4.87k", 350, y0 + 25, f"{t}_SCONF", "GND"); c(sh, nx("C"), "470n", 365, y0 + 25, f"{t}_NRSS", "GND")
        sh.place("Device", "L", f"L{81 + i}", "XGL4030-222MEC 2.2u", "radar:Coilcraft_XGL4030-222MEC", 450, y0 - 10, {1: f"{t}_SW", 2: f"{t}_VO"}, rot=90)
        x = 470
        if big:
            c(sh, nx("C"), "47u/10V", x, y0 + 15, f"{t}_VO", "GND", C1210); x += 15
        for k in range(2 if big else 3):
            c(sh, nx("C"), "22u/10V", x, y0 + 15, f"{t}_VO", "GND", C0805); x += 15
        sh.place("Device", "FerriteBead", f"FB{81 + i}", "8R@100MHz >=5A (BLE18PS080SN1)", FBP, 450, y0 + 40, {1: f"{t}_VO", 2: f"{t}_OUT"}, rot=90)
        for k in range(ncf):
            c(sh, nx("C"), "22u/10V", 470 + 15 * k, y0 + 55, f"{t}_OUT", "GND", C0805)
        r(sh, nx("R"), r1, 535, y0 + 30, f"{t}_OUT", f"{t}_FB"); r(sh, nx("R"), "4.87k", 550, y0 + 30, f"{t}_FB", "GND")
        r(sh, nx("R"), "0R", 570, y0 + 30, f"{t}_OUT", rail, fp="Resistor_SMD:R_0805_2012Metric")
        pwr_flag(sh, 10 + i, rail, 590, y0 + 30)
    # LDOs: (ref, rail in, rail out, RNR/SS, RFB_PG top, comment)
    ldos = [("U87", "+3V8", "+3V3_A", "22.1k", "137k"), ("U88X", "+2V4", "+1V8_A", "12.0k", "71.5k"), ("U89", "+2V4", "+1V8_D", "12.0k", "71.5k")]
    names = ["U89", "U90", "U91"]
    for i, (_, vin, vout, rnr, rt) in enumerate(ldos):
        u = names[i]; n = 100 + 20 * i; y0 = 90 + 110 * i
        t = vout.strip("+")
        nets = {1: vin, 3: vin, 9: vout, 8: vout, 7: f"{t}_NRSS", 5: f"{t}_FBPG", 4: "PG_ALL", 6: "GND"}
        sh.place("radar", "TPS7A94", u, "TPS7A94DSCR", "Package_SON:Texas_DSC0010J", 700, y0, nets)
        c(sh, nx("C"), "10u/10V", 650, y0 - 10, vin, "GND", C0805); c(sh, nx("C"), "100n", 665, y0 - 10, vin, "GND")
        r(sh, nx("R"), rnr, 650, y0 + 20, f"{t}_NRSS", "GND"); c(sh, nx("C"), "4u7", 665, y0 + 20, f"{t}_NRSS", "GND", C0805)
        c(sh, nx("C"), "10u/10V", 760, y0 - 10, vout, "GND", C0805); c(sh, nx("C"), "100n", 775, y0 - 10, vout, "GND")
        r(sh, nx("R"), rt, 760, y0 + 20, vout, f"{t}_FBPG"); r(sh, nx("R"), "10k", 775, y0 + 20, f"{t}_FBPG", "GND")
    # 3.3 V_D: TPS7A20 fixed 3.3 V (TPS7A2033PDBVR; library symbol is the generic fixed-output SOT-23-5)
    sh.place("radar", "TPS7A2033", "U92", "TPS7A2033PDBVR", "radar:TI_TPS7A2033PDBVR_SOT-23-5", 700, 430, {1: "+3V8", 3: "+3V8", 5: "+3V3_D", 2: "GND"})
    c(sh, nx("C"), "4u7/10V", 650, 420, "+3V8", "GND", C0805); c(sh, nx("C"), "4u7/10V", 760, 420, "+3V3_D", "GND", C0805)
    register(project, "power", sh, "A1", (f"{project} - power", "0.1", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- carrier clock sheet (XO + AD9508, pin-strapped)
def carrier_clocks(project):
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "clocks")], 5, f"{project}/clocks")
    sh.note("CLOCKS (design/CARRIER_DESIGN_INPUT.md section 4): supply +3V3_A -> ferrite FB950 -> +3V3_CLK feeds the XO, the AD9508 and its straps (the AFE has its own ferrites on the power/afe sheets); CCHD-950 100 MHz XO -> 0R link -> AD9508 CLK (single-ended CMOS, IN_SEL low, CLK* AC-coupled to GND), pin-strapped (PROG_SEL = 1).\n"
            "Straps: S0/S2 8.2k to GND (OUT0/OUT2 /4 = 25 MHz), S1/S3 820R to GND (OUT1/OUT3 /1 = 100 MHz), S4/S5 820R to VDD (LVDS outputs). The straps are read at power-on or after a SYNC toggle.\n"
            "OUT0 25 MHz -> AFE CLKIN P/N (AC coupling + 100R termination, nets AFE_CLKIN_P/N go to the afe sheet); OUT1 100 MHz -> J1_REF_P/N (RMI pins 27/28); OUT2 25 MHz -> SYSCLK25_P/N (i9 bank 7 clock pair; on-chip 100R, DNP 100R footprint); OUT3 100 MHz -> two U.FL REF OUT P/N (LO coax fallback / phase-1 REF OUT).\n"
            "SYNC (active low, FPGA open drain) = AD9508_SYNC_N; RESET = AD9508_RESET_N (24k internal pull-up, test point; the reset-button link is on the ui sheet). SPI fallback: remove the straps and fit 0R links from FPGA pins to S0..S3 (no FPGA pins are assigned, add them if ever needed); then hold the AFE in PDN until the FPGA has programmed /4.\n"
            "No slave mode on this board (decided 2026-10-13): a future multi-carrier slave needs a differential REF_IN (two U.FL, AC coupling, IN_SEL high), see design/CARRIER_DESIGN_INPUT.md 4a. TRIG_IN/TRIG_OUT FPGA pins are reserved.", 20, 20)
    V = "+3V3_CLK"        # clock branch: the XO, the AD9508 and its straps hang behind a ferrite from +3V3_A (rev 0.4.10), so their switching currents stay off the AFE side
    sh.place("Device", "FerriteBead", "FB950", "80R@100MHz", "Inductor_SMD:L_0603_1608Metric", 100, 55, {1: "+3V3_A", 2: V}, rot=90)
    pwr_flag(sh, 60, V, 130, 70)                       # the ferrite is passive: the branch needs its own flag
    # XO
    sh.place("radar", "CCHD-950", "Y95", "CCHD-950-100.000", "radar:Crystek_CCHD-950_9x14mm", 60, 100, {4: V, 3: "XO_OUT", 2: "GND"})
    c(sh, "C950", "100n", 30, 85, V, "GND"); c(sh, "C951", "10u/6.3V", 45, 85, V, "GND", C0805)
    r(sh, "R950", "33", 90, 100, "XO_OUT", "XO_S")
    r(sh, "R951", "0R", 110, 100, "XO_S", "REF_CLK")
    # AD9508
    nets = {21: "REF_CLK", 22: "REF_CLKB_AC", 23: "GND", 20: "AD9508_SYNC_N", 18: "AD9508_RESET_N", 15: "AD9508_PROGSEL",
            19: "AD9508_S0", 24: "AD9508_S1", 1: "AD9508_S2", 4: "AD9508_S3", 9: "AD9508_S4", 10: "AD9508_S5",
            2: "AFE_CLK_P", 3: "AFE_CLK_N", 7: "J1_REF_P", 8: "J1_REF_N", 11: "SYSCLK25_P", 12: "SYSCLK25_N", 16: "REFOUT_P", 17: "REFOUT_N",
            6: V, 5: "AD9508_XCAP0", 14: "AD9508_XCAP1", 25: "GND"}
    sh.place("radar", "AD9508", "U95", "AD9508BCPZ", "radar:ADI_AD9508BCPZ_LFCSP-24", 200, 120, nets)
    c(sh, "C952", "100n", 150, 100, "REF_CLKB_AC", "GND")
    # straps below the IC, away from its pin labels: S0..S3 to GND in one row, S4/S5/PROG_SEL to the rail in another, then the cap rows
    for i, (ref, val, n) in enumerate([("R954", "8.2k", "S0"), ("R955", "820", "S1"), ("R956", "8.2k", "S2"), ("R957", "820", "S3")]):
        r(sh, ref, val, 110 + 20 * i, 200, f"AD9508_{n}", "GND")
    for i, (ref, val, n, rail) in enumerate([("R958", "820", "AD9508_S4", V), ("R959", "820", "AD9508_S5", V), ("R960", "1k", "AD9508_PROGSEL", V)]):
        r(sh, ref, val, 210 + 20 * i, 215, n, rail)
    c(sh, "C953", "470n", 110, 250, "AD9508_XCAP0", "GND"); c(sh, "C954", "470n", 130, 250, "AD9508_XCAP1", "GND")
    for i, ref in enumerate(("C955", "C956", "C957", "C958")):
        c(sh, ref, "10u/6.3V" if i % 2 == 0 else "100n", 290 + 15 * i, 250, V, "GND", C0805 if i % 2 == 0 else C0402)
    sh.place("Connector", "TestPoint", "TP95", "AD9508 RESET", "TestPoint:TestPoint_Pad_D1.0mm", 270, 100, {1: "AD9508_RESET_N"})
    # OUT0 -> AFE (AC coupling + termination)
    c(sh, "C960", "100n", 300, 100, "AFE_CLK_P", "AFE_CLKIN_P", rot=90); c(sh, "C961", "100n", 300, 120, "AFE_CLK_N", "AFE_CLKIN_N", rot=90)
    r(sh, "R961", "100", 350, 110, "AFE_CLKIN_P", "AFE_CLKIN_N", rot=0)
    # OUT2 -> FPGA: DNP external termination
    r(sh, "R962", "100 DNP", 350, 170, "SYSCLK25_P", "SYSCLK25_N", rot=0, dnp=True)
    # OUT3 -> U.FL pair
    sh.place("Connector", "Conn_Coaxial", "J96", "U.FL REF OUT P", "Connector_Coaxial:U.FL_Hirose_U.FL-R-SMT-1_Vertical", 300, 160, {1: "REFOUT_P", 2: "GND"})
    sh.place("Connector", "Conn_Coaxial", "J97", "U.FL REF OUT N", "Connector_Coaxial:U.FL_Hirose_U.FL-R-SMT-1_Vertical", 300, 185, {1: "REFOUT_N", 2: "GND"})
    register(project, "clocks", sh, "A3", (f"{project} - clocks", "0.1", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- carrier AFE sheet (AFE5801 + input network + SDOUT level shifter)
def carrier_afe(project):   # FROZEN pre-rev-0.4.22 input mapping, see the note above SLOT_NAMES
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "afe")], 6, f"{project}/afe")
    sh.note("AFE5801 (design/CARRIER_DESIGN_INPUT.md sections 5-6). ch1 <- J2_IF1, ch2 <- J3_IF1 (ground-sensed pairs, mode A: R_N 0R; mode B: remove R_N, fit C_g), ch3/ch4 <- J2/J3 IF2 (coupling caps DNP for the future 2-channel card, inputs terminated until then), ch5 <- U.FL TEST5 (50R at the connector), ch6 <- U.FL TEST6 (DNP), ch7 <- J1_IF1, ch8 <- J1_IF2 (LO slot, coupling caps DNP, inputs terminated until a card drives them).\n"
            "Per leg: 3.3 nF C0G coupling (alternatives 100 nF 318 Hz, 1 nF 32 kHz, 330 pF 96 kHz) against the internal 5k bias: fc = 9.6 kHz. Termination chain for unused inputs: 100 nF + 50R to GND.\n"
            "Supplies (EVM style, each through a ferrite from its LDO): AVDD18 3x100 nF, DVDD18 2x100 nF, AVDD3 100 nF, FVDD (pin 28) 3.3 V_A + 100 nF + 10 uF. VCM pins 17/64 1 uF each, VREF_IN 1 uF + 100 nF + test point. Pin 60 10k to GND (EVM SCAN_MODE). PDN 10k to GND (FPGA-controlled). SPI pull-ups 10k DNP. SYNC (pin 58) unused.\n"
            "SDOUT is 1.8 V: SN74AXC4T774 (VCCA 1V8_D, VCCB 3V3_D, DIR1 high = A to B, OE low), unused channels A inputs to GND. LVDS lanes AFE_D1..D8, DCLK, FCLK go straight to the fpga sheet nets (terminated on-chip by the ECP5 DIFFRESISTOR). Clock: AFE_CLKIN_P/N from the clocks sheet. Registers to set after power-up: SOFTWARE_RESET, PDN channels 3-8, FILTER_BW 7.5 MHz, gain (design input section 5).", 20, 12)
    cn = {"C": 1000, "R": 1000}
    def nc(): cn["C"] += 1; return f"C{cn['C']}"
    def nr(): cn["R"] += 1; return f"R{cn['R']}"
    CG = "3n3 C0G"
    # AFE pins by channel: (P pin, M pin)
    ins = {1: (1, 2), 2: (3, 4), 3: (5, 6), 4: (7, 8), 5: (9, 10), 6: (11, 12), 7: (13, 14), 8: (15, 16)}
    nets = {}
    for ch, (p, m) in ins.items():
        nets[p] = f"AFE_IN{ch}P"; nets[m] = f"AFE_IN{ch}M"
    nets.update({21: "AFE_CLKIN_P", 22: "AFE_CLKIN_N", 17: "AFE_VCM", 25: "AFE_VREF_IN",
                 18: "AFE_AVDD3", 19: "AFE_AVDD18", 28: "AFE_FVDD", 30: "AFE_DVDD18", 20: "GND", 29: "GND",
                 60: "AFE_SCANMODE", 58: "AFE_SYNC_NC", 26: None, 27: None})
    lanes = {"D1": (50, 49), "D2": (48, 47), "D3": (46, 45), "D4": (44, 43), "D5": (38, 37), "D6": (36, 35), "D7": (34, 33), "D8": (32, 31), "DCLK": (42, 41), "FCLK": (40, 39)}
    for n, (p, m) in lanes.items():
        nets[p] = f"AFE_{n}_P"; nets[m] = f"AFE_{n}_N"
    nets.update({56: "AFE_SCLK", 55: "AFE_SDATA", 54: "AFE_SEN", 53: "AFE_SDOUT_1V8", 57: "AFE_RESET", 59: "AFE_PDN"})
    nets = {k: v for k, v in nets.items() if v}
    sh.retype("radar", "AFE5801", {"60": "passive", "58": "passive"})
    sh.retype("radar", "SN74AXC4T774", {"4": "passive", "5": "passive", "6": "passive"})   # unused A inputs are grounded
    sh.place("radar", "AFE5801", "U96", "AFE5801IRGCT", "Package_DFN_QFN:QFN-64-1EP_9x9mm_P0.5mm_EP7.35x7.35mm", 330, 230, nets)
    # ---- input network
    def leg_cap(ref_net, pin_net, y, x=40, val=CG, dnp=False):
        c(sh, nc(), val + (" DNP" if dnp else ""), x, y, ref_net, pin_net, rot=90)
        if dnp: sh.items[-1] = sh.items[-1].replace("(dnp no)", "(dnp yes)")
    ROW, LEG = 32, 16                          # row pitch per channel and distance between its P and M legs (long net labels need the room)
    def chain(pin_net, y, x=180):
        c(sh, nc(), "100n", x, y, pin_net, f"{pin_net}_T", rot=90); r(sh, nr(), "50", x + 22, y, f"{pin_net}_T", "GND")
    pos = {1: 0, 3: 1, 2: 2, 4: 3}            # rows: the J2 channels (1, 3) together, then the J3 channels (2, 4), so each slot's IF pins form one bus segment
    for ch, (con, ifn) in {1: ("J2", "IF1"), 2: ("J3", "IF1")}.items():
        y = 40 + ROW * pos[ch]
        leg_cap(f"{con}_{ifn}_P", f"AFE_IN{ch}P", y)
        r(sh, nr(), "0R", 40, y + LEG, f"{con}_{ifn}_N", f"CH{ch}_NX")                   # mode A link R_N
        leg_cap(f"CH{ch}_NX", f"AFE_IN{ch}M", y + LEG, x=100)
        c(sh, nc(), "100n DNP", 140, y + LEG, f"CH{ch}_NX", "GND")                         # mode B: C_g
        sh.items[-1] = sh.items[-1].replace("(dnp no)", "(dnp yes)")
    for ch, con in {3: "J2", 4: "J3"}.items():
        y = 40 + ROW * pos[ch]
        for leg, sfx in (("P", "P"), ("M", "N")):
            leg_cap(f"{con}_IF2_{sfx}", f"AFE_IN{ch}{leg}", y + (0 if leg == "P" else LEG), dnp=True)
            chain(f"AFE_IN{ch}{leg}", y + (0 if leg == "P" else LEG))
    # TEST5 / TEST6
    for ch, ref, y, dnp in ((5, "J98", 40 + ROW * 4, False), (6, "J99", 40 + ROW * 5, True)):
        sh.place("Connector", "Conn_Coaxial", ref, f"U.FL TEST{ch}" + (" (DNP)" if dnp else ""), "Connector_Coaxial:U.FL_Hirose_U.FL-R-SMT-1_Vertical", 40, y, {1: f"TEST{ch}_S", 2: "GND"}, dnp=dnp)
        r(sh, nr(), "50" + (" DNP" if dnp else ""), 70, y, f"TEST{ch}_S", "GND", dnp=dnp)
        c(sh, nc(), CG + (" DNP" if dnp else ""), 100, y, f"TEST{ch}_S", f"AFE_IN{ch}P", rot=90)
        if dnp: sh.items[-1] = sh.items[-1].replace("(dnp no)", "(dnp yes)")
        c(sh, nc(), "100n", 140, y + LEG, f"AFE_IN{ch}M", "GND")
        if dnp:
            chain(f"AFE_IN{ch}P", y - LEG)
    for ch, ifn in ((7, "IF1"), (8, "IF2")):                  # J1 (LO slot) IF pairs: spare channels, coupling caps DNP, inputs terminated until a card drives them
        y = 40 + ROW * {7: 6, 8: 7}[ch]
        leg_cap(f"J1_{ifn}_P", f"AFE_IN{ch}P", y, dnp=True)
        chain(f"AFE_IN{ch}P", y)
        r(sh, nr(), "0R", 40, y + LEG, f"J1_{ifn}_N", f"CH{ch}_NX")                          # mode A link R_N (as ch1/ch2)
        leg_cap(f"CH{ch}_NX", f"AFE_IN{ch}M", y + LEG, x=100, dnp=True)
        c(sh, nc(), "100n DNP", 140, y + LEG, f"CH{ch}_NX", "GND")                            # mode B: C_g
        sh.items[-1] = sh.items[-1].replace("(dnp no)", "(dnp yes)")
        chain(f"AFE_IN{ch}M", y + LEG)
    # ---- supplies and decoupling
    sx = 430; sy = 40
    for k, (src, dst, caps) in enumerate([("+3V3_A", "AFE_AVDD3", ["100n"]), ("+1V8_A", "AFE_AVDD18", ["100n"] * 3),
                                          ("+3V3_A", "AFE_FVDD", ["100n", "10u/6.3V"]), ("+1V8_D", "AFE_DVDD18", ["100n"] * 2)]):
        y = sy + 30 * k
        sh.place("Device", "FerriteBead", f"FB{1001 + k}", "80R@100MHz", "Inductor_SMD:L_0603_1608Metric", sx, y, {1: src, 2: dst}, rot=90)
        for j, v in enumerate(caps):
            c(sh, nc(), v, sx + 25 + 15 * j, y + 12, dst, "GND", C0805 if v.startswith("10u") else C0402)
        pwr_flag(sh, 30 + k, dst, sx + 90, y)
    c(sh, nc(), "1u", sx, sy + 130, "AFE_VCM", "GND"); c(sh, nc(), "1u", sx + 15, sy + 130, "AFE_VCM", "GND")
    c(sh, nc(), "1u", sx, sy + 165, "AFE_VREF_IN", "GND"); c(sh, nc(), "100n", sx + 15, sy + 165, "AFE_VREF_IN", "GND")
    sh.place("Connector", "TestPoint", "TP96", "AFE VREF_IN", "TestPoint:TestPoint_Pad_D1.0mm", sx + 40, sy + 165, {1: "AFE_VREF_IN"})
    r(sh, nr(), "10k", sx, sy + 205, "AFE_SCANMODE", "GND"); r(sh, nr(), "10k", sx + 15, sy + 205, "AFE_PDN", "GND")
    for k, n in enumerate(("AFE_SCLK", "AFE_SDATA", "AFE_SEN")):
        r(sh, nr(), "10k DNP", sx + 35 + 15 * k, sy + 205, n, "+3V3_D", dnp=True)
    # ---- SDOUT level shifter
    nets = {3: "AFE_SDOUT_1V8", 14: "AFE_SDOUT", 1: "+1V8_D", 9: "GND", 16: "+1V8_D", 15: "+3V3_D", 10: "GND",
            4: "GND", 5: "GND", 6: "GND", 2: "+1V8_D", 7: "+1V8_D", 8: "+1V8_D", 13: "LS_B2_NC", 12: "LS_B3_NC", 11: "LS_B4_NC"}
    sh.place("radar", "SN74AXC4T774", "U97", "SN74AXC4T774PWR", "Package_SO:TSSOP-16_4.4x5mm_P0.65mm", 520, 200, nets)
    c(sh, nc(), "100n", 490, 180, "+1V8_D", "GND"); c(sh, nc(), "100n", 550, 180, "+3V3_D", "GND")
    register(project, "afe", sh, "A2", (f"{project} - AFE5801", "0.1", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- LO power + Tx interlock (design/LO_DESIGN_INPUT.md 3.9-3.10, rev 0.3.3)
TP = "TestPoint:TestPoint_Pad_D1.5mm"
QFN20_RGW = "Package_DFN_QFN:Texas_RGW0020A_VQFN-20-1EP_5x5mm_P0.65mm_EP3.15x3.15mm"
SOT236 = "Package_TO_SOT_SMD:SOT-23-6"
# TPS7A4700 ANY-OUT pins (datasheet Table 4-1): pin -> added voltage when tied to GND; Vout = 1.4 V + sum
ANYOUT = {4: 6.4, 5: 6.4, 6: 3.2, 8: 1.6, 9: 0.8, 10: 0.4, 11: 0.2, 12: 0.1}
ANYOUT_NAME = {4: "6P4V2", 5: "6P4V1", 6: "3P2V", 8: "1P6V", 9: "0P8V", 10: "0P4V", 11: "0P2V", 12: "0P1V"}

def lo_power(project):
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "power")], 4, f"{project}/power")
    sh.note("POWER + Tx INTERLOCK (design/LO_DESIGN_INPUT.md 3.5, 3.9, 3.10, rev 0.3.3). Linear regulators only.\n"
            "TPS7A4700 ANY-OUT (1.4 V + pins tied to GND, datasheet Table 6-1): 6.0 V = 3P2V+0P8V+0P4V+0P2V, 5.0 V = 3P2V+0P4V, 10 V = 6P4V2+1P6V+0P4V+0P2V; unused program pins open. No PG pin on the TPS7A4700.\n"
            "TPS7A94 (from +5V0, VIN max 5.7 V): Vout = 150 uA x R(NR/SS): 22.1k = 3.3 V, 20.0k = 3.0 V; FB_PG trip 0.2 V: 137k/10k and 124k/10k = PG at ~89 %, parallel < 12.5k (100 % current limit); EN_UV tied to IN.\n"
            "PGOOD_local = RMI_PGOOD: wired-AND of the two TPS7A94 PG outputs (open drain; 100k pull-up on the rmi sheet). +5V0 is covered through them; +6V0 is not monitored (TP).\n"
            "Each rail: regulator output -> 0 ohm link -> rail, test points on both sides (remove the link to measure the current).", 15, 15)
    def anyout(ref, x, y, vin, en, out, vset, dnp=False):
        nets = {15: vin, 16: vin, 13: en, 14: f"NR_{out[:3]}", 1: out, 20: out, 3: out, 7: "GND", 21: "GND"}     # every pin named (symbols unstacked 2026-11-05)
        left, tied = round((vset - 1.4) * 10), []
        for p in (4, 6, 8, 9, 10, 11, 12):                     # largest step first; one 6.4 V pin is enough here
            if round(ANYOUT[p] * 10) <= left:
                tied.append(p); left -= round(ANYOUT[p] * 10)
        assert left == 0, (ref, vset)
        for p in ANYOUT: nets[p] = "GND" if p in tied else f"{ref}_{ANYOUT_NAME[p]}_NC"
        sh.place("radar", "TPS7A4700", ref, "TPS7A4700RGWR", QFN20_RGW, x, y, nets, dnp=dnp)
    def link(ref, tpa, tpb, x, y, a, b, dnp=False):
        r(sh, ref, "0R", x, y, a, b, rot=90, fp="Resistor_SMD:R_0805_2012Metric", dnp=dnp)
        sh.place("Connector", "TestPoint", tpa, f"TP {a}", TP, x - 12, y - 12, {1: a}, dnp=dnp)
        sh.place("Connector", "TestPoint", tpb, f"TP {b}", TP, x + 12, y - 12, {1: b}, dnp=dnp)
    # 6.0 V for the two PMA3 stages, switched by GAIN_EN
    anyout("U10", 72, 80, "+6V5", "GAIN_EN", "6V0_OUT", 6.0)
    c(sh, "C100", "10u/16V", 25, 105, "+6V5", "GND", C0805); c(sh, "C101", "100n", 38, 105, "+6V5", "GND"); c(sh, "C102", "1u", 51, 105, "NR_6V0", "GND")
    c(sh, "C103", "47u/10V", 95, 110, "6V0_OUT", "GND", C1210); c(sh, "C104", "100n", 108, 110, "6V0_OUT", "GND")
    link("R100", "TP100", "TP101", 125, 80, "6V0_OUT", "+6V0")
    pwr_flag(sh, 1, "+6V0", 140, 60)
    pwr_flag(sh, 9, "GND", 25, 60)
    # 5.0 V: LMX2491 Vcp, HSWA2, feeds the 3.3 / 3.0 V LDOs
    anyout("U11", 72, 170, "+6V5", "+6V5", "5V0_OUT", 5.0)
    c(sh, "C105", "10u/16V", 25, 195, "+6V5", "GND", C0805); c(sh, "C106", "100n", 38, 195, "+6V5", "GND"); c(sh, "C107", "1u", 51, 195, "NR_5V0", "GND")
    c(sh, "C108", "47u/10V", 95, 200, "5V0_OUT", "GND", C1210); c(sh, "C109", "100n", 108, 200, "5V0_OUT", "GND")
    link("R101", "TP102", "TP103", 125, 170, "5V0_OUT", "+5V0")
    pwr_flag(sh, 2, "+5V0", 140, 150)
    # 10 V from 12 V: OPA210 active loop-filter option only (DNP)
    anyout("U12", 72, 255, "+12V", "+12V", "10V_OUT", 10.0, dnp=True)
    c(sh, "C110", "10u/25V DNP", 25, 280, "+12V", "GND", C1206); c(sh, "C111", "1u DNP", 51, 280, "NR_10V", "GND")
    c(sh, "C112", "47u/16V DNP", 95, 285, "10V_OUT", "GND", C1210)
    link("R102", "TP104", "TP105", 125, 255, "10V_OUT", "+10V", dnp=True)
    pwr_flag(sh, 3, "+10V", 140, 235)
    sh.note("U12 +10V: only for the OPA210 active loop-filter option (DNP with its parts).", 75, 240)
    # TPS7A94: 3.3 V (LMX2491 Vcc, EEPROM, logic) and 3.0 V (HMC431)
    for i, (u, out, rail, rnr, rtop) in enumerate([("U13", "3V3_OUT", "+3V3", "22.1k", "137k"), ("U14", "3V0_OUT", "+3V0", "20.0k", "124k")]):
        x0, y0, n = 215, 80 + 90 * i, 120 + 10 * i
        t = out[:3]
        sh.place("radar", "TPS7A94", u, "TPS7A94DSCR", "Package_SON:Texas_DSC0010J", x0, y0,
                 {1: "+5V0", 2: "+5V0", 3: "+5V0", 9: out, 10: out, 8: out, 7: f"NRSS_{t}", 5: f"FBPG_{t}", 4: "RMI_PGOOD", 6: "GND", 11: "GND"})
        c(sh, f"C{n}", "10u/10V", x0 - 45, y0 - 10, "+5V0", "GND", C0805); c(sh, f"C{n + 1}", "100n", x0 - 32, y0 - 10, "+5V0", "GND")
        r(sh, f"R{n}", rnr, x0 + 45, y0 + 40, f"NRSS_{t}", "GND"); c(sh, f"C{n + 2}", "4u7/10V", x0 + 58, y0 + 40, f"NRSS_{t}", "GND", C0805)
        c(sh, f"C{n + 3}", "10u/10V", x0 + 30, y0 - 25, out, "GND", C0805); c(sh, f"C{n + 4}", "100n", x0 + 43, y0 - 25, out, "GND")
        r(sh, f"R{n + 1}", rtop, x0 + 80, y0 + 30, out, f"FBPG_{t}"); r(sh, f"R{n + 2}", "10k", x0 + 80, y0 + 45, f"FBPG_{t}", "GND")
        link(f"R{n + 3}", f"TP{106 + 2 * i}", f"TP{107 + 2 * i}", x0 + 100, y0, out, rail)
        pwr_flag(sh, 4 + i, rail, x0 + 115, y0 - 20)
    # VCO supply: HMC431 3.0 V (fitted) or 5.0 V for the V940ME03-LF alternative (was ROS-5776-119+ until 2026-11-08)
    r(sh, "R140", "0R", 330, 200, "+3V0", "+3V0_VCO", rot=90); r(sh, "R141", "0R DNP", 330, 220, "+5V0", "+3V0_VCO", rot=90, dnp=True)
    pwr_flag(sh, 6, "+3V0_VCO", 350, 185)
    sh.note("+3V0_VCO: HMC431 on 3.0 V (R140). V940ME03-LF alternative: remove R140, fit R141 (5.0 V).", 300, 235)
    # ---- Tx interlock (3.3 V logic, 74LVC1G)
    sh.note("Tx INTERLOCK (rev 0.3.3):\n"
            "TX_ON = NOT(RMI_GPIO2) AND LOCK_QUAL AND PGOOD -> HSWA2 Control 2 (high = Tx passes; 100k pull-down = muted when the logic is unpowered).\n"
            "GAIN_EN = RMI_GPIO4 AND PGOOD AND RMI_GPIO5 (CE) -> EN of the 6.0 V LDO (PMA3 bias; 100k pull-down = off). No lock term here: the PLL feedback is tapped after PMA3-T,\n"
            "so gating the bias on lock would keep the PLL from ever locking (start-up deadlock). Loss of lock mutes Tx through TX_ON only.\n"
            "LOCK_QUAL = LOCK_DET (LMX2491 TRIG2, lock detect once programmed) via R150; 100k pull-down = 'unlocked' before SPI programming; R151 (DNP) bypasses the lock condition if it chatters during ramps.\n"
            "HSW_CTRL1 (HSWA2 Control 1): GND through R153. Complementary option (DNP): fit U18 + R152, remove R153 (muted = COM -> RF1 into 50 ohm).", 170, 262)
    sh.place("74xGxx", "74LVC1G04", "U15", "74LVC1G04", SOT235, 200, 320, {2: "RMI_GPIO2", 4: "TX_REQ", 3: "GND", 5: "+3V3"})
    c(sh, "C150", "100n", 215, 300, "+3V3", "GND")
    sh.place("74xGxx", "74LVC1G11", "U16", "74LVC1G11", SOT236, 260, 320, {1: "TX_REQ", 3: "LOCK_QUAL", 6: "RMI_PGOOD", 4: "TX_ON", 2: "GND", 5: "+3V3"})
    c(sh, "C151", "100n", 275, 300, "+3V3", "GND")
    r(sh, "R154", "100k", 300, 340, "TX_ON", "GND")
    sh.place("74xGxx", "74LVC1G11", "U17", "74LVC1G11", SOT236, 260, 380, {1: "RMI_GPIO4", 3: "RMI_PGOOD", 6: "RMI_GPIO5", 4: "GAIN_EN", 2: "GND", 5: "+3V3"})
    c(sh, "C152", "100n", 275, 360, "+3V3", "GND")
    r(sh, "R155", "100k", 300, 400, "GAIN_EN", "GND")
    r(sh, "R150", "0R", 180, 360, "LOCK_DET", "LOCK_QUAL", rot=90); r(sh, "R156", "100k", 205, 380, "LOCK_QUAL", "GND")
    r(sh, "R151", "0R DNP", 180, 395, "+3V3", "LOCK_QUAL", rot=90, dnp=True)
    sh.place("74xGxx", "74LVC1G04", "U18", "74LVC1G04 DNP", SOT235, 350, 320, {2: "TX_ON", 4: "TX_ON_N", 3: "GND", 5: "+3V3"}, dnp=True)
    c(sh, "C153", "100n DNP", 365, 300, "+3V3", "GND")
    r(sh, "R152", "0R DNP", 380, 340, "TX_ON_N", "HSW_CTRL1", rot=90, dnp=True); r(sh, "R153", "0R", 395, 360, "HSW_CTRL1", "GND")
    register(project, "power", sh, "A2", (f"{project} - power and Tx interlock", "0.1", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- LO PLL: reference, LMX2491, loop filter, VCO (design/LO_DESIGN_INPUT.md 3.1-3.4)
UFL = "Connector_Coaxial:U.FL_Hirose_U.FL-R-SMT-1_Vertical"
PAT = "RF_Converter:RF_Attenuator_Susumu_PAT1220"
MM8130 = "radar:Murata_MM8130-2600_SWF"
C0603 = "Capacitor_SMD:C_0603_1608Metric"

def lo_pll(project):
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "pll")], 3, f"{project}/pll")
    sh.note("PLL (design/LO_DESIGN_INPUT.md 3.1-3.4, rev 0.3.3): 100 MHz LVDS reference -> LMX2491 (fPD 100 MHz: R = 1, OSC_DIFFR = 0, see the note at the reference input) -> passive 3rd-order loop filter -> HMC431 VCO -> 3 dB pad -> VCO_PAD_OUT (rf sheet, W0).\n"
            "Fin comes back from the rf sheet (FIN_TAP: resistive tap on the PMA3-T output) through a 0 dB pad position and an MM8130 test connector.\n"
            "LMX2491 per datasheet Figure 14: 100 nF at every supply pin, Fin AC-coupled, Fin* AC-coupled into 51 ohm (matches the source seen by Fin); Rset (23) is NC. RF DC blocks: C0G ~6.8 pF (series resonance near 5.8 GHz).\n"
            "Mezzanine outputs (MUXout, MOD, TRIG2) have 100 ohm series resistors (MEZZ_INTERFACE.md 4d).", 15, 15)
    # ---- reference input: RMI REF (fitted) | U.FL REF_ALT pair | single-ended U.FL
    sh.note("REFERENCE: one source fitted at a time. Default RMI_REF_P/N (R200/R201). Coax fallback: REF_ALT_P/N U.FL pair from the carrier's REF OUT (fit R202/R203, remove R200/R201).\n"
            "Single-ended bench generator: J22 via R204, R205 grounds the N side, R207 in parallel with R206 = 50 ohm load (remove R200-R203).\n"
            "100 ohm termination on the driver side (DC path for the LVDS current), then 100 nF AC coupling to OSCin/OSCin* (datasheet 7.3.1).\n"
            "OSC_DIFFR (PLL_R_DIFF, R27[2]) must stay 0: it selects the differential R counter for OSCin > 600 MHz and restricts R to 2/4/8/16; it has nothing to do with a differential input.", 15, 50)
    r(sh, "R200", "0R", 60, 100, "RMI_REF_P", "REF_P_SEL", rot=90); r(sh, "R201", "0R", 60, 125, "RMI_REF_N", "REF_N_SEL", rot=90)
    sh.place("Connector", "Conn_Coaxial", "J20", "U.FL REF_ALT_P", UFL, 20, 150, {1: "REF_ALT_P", 2: "GND"})
    sh.place("Connector", "Conn_Coaxial", "J21", "U.FL REF_ALT_N", UFL, 20, 175, {1: "REF_ALT_N", 2: "GND"})
    sh.place("Connector", "Conn_Coaxial", "J22", "U.FL REF single-ended (bench)", UFL, 20, 200, {1: "REF_SE", 2: "GND"})
    r(sh, "R202", "0R DNP", 60, 150, "REF_ALT_P", "REF_P_SEL", rot=90, dnp=True); r(sh, "R203", "0R DNP", 60, 175, "REF_ALT_N", "REF_N_SEL", rot=90, dnp=True)
    r(sh, "R204", "0R DNP", 60, 200, "REF_SE", "REF_P_SEL", rot=90, dnp=True); r(sh, "R205", "0R DNP", 95, 200, "REF_N_SEL", "GND", dnp=True)
    r(sh, "R206", "100", 100, 112, "REF_P_SEL", "REF_N_SEL", rot=0); r(sh, "R207", "100 DNP", 115, 200, "REF_P_SEL", "GND", dnp=True)
    c(sh, "C200", "100n", 135, 100, "REF_P_SEL", "OSCIN_P", rot=90); c(sh, "C201", "100n", 135, 125, "REF_N_SEL", "OSCIN_N", rot=90)
    # ---- LMX2491
    sh.place("radar", "LMX2491", "U20", "LMX2491RTWR", "Package_DFN_QFN:WQFN-24-1EP_4x4mm_P0.5mm_EP2.6x2.6mm", 230, 140,
             {9: "OSCIN_P", 10: "OSCIN_N", 4: "FIN_IN", 5: "FINB_IN", 13: "RMI_GPIO5", 14: "RMI_SPI_SCLK", 15: "RMI_SPI_MOSI", 16: "RMI_SPI_CS0_N",
              24: "CPOUT", 17: "MUXOUT", 12: "LMX_MOD", 20: "RMI_GPIO0", 21: "LOCK_DET", 22: "+5V0",
              6: "+3V3", 7: "+3V3", 8: "+3V3", 18: "+3V3", 19: "+3V3", 1: "GND", 2: "GND", 3: "GND", 11: "GND", 25: "GND"})
    for k, x in enumerate((180, 193, 206, 219, 232)): c(sh, f"C{202 + k}", "100n", x, 85, "+3V3", "GND")
    c(sh, "C207", "10u/10V", 245, 85, "+3V3", "GND", C0805)
    c(sh, "C208", "100n", 265, 85, "+5V0", "GND"); c(sh, "C209", "1u", 278, 85, "+5V0", "GND")
    sh.note("C202-C206: one 100 nF at each Vcc pin (6, 7, 8, 18, 19), C208 at Vcp (22).", 175, 70)
    r(sh, "R208", "100", 300, 160, "MUXOUT", "RMI_SPI_MISO", rot=90)
    r(sh, "R209", "100", 300, 180, "LMX_MOD", "RMI_GPIO1", rot=90)
    r(sh, "R210", "100", 300, 200, "LOCK_DET", "RMI_GPIO3", rot=90)
    sh.note("CE = RMI_GPIO5 (100k pull-down on the rmi sheet). TRIG1 = RMI_GPIO0 (ramp trigger in). TRIG2 = lock detect (LOCK_DET: to the FPGA through R210 and to the Tx interlock on the power sheet).\n"
            "MOD = ramp flag out (RMI_GPIO1). MUXout = SPI readback (RMI_SPI_MISO). LE = RMI_SPI_CS0_N (data latched on the rising edge).", 175, 222)
    # ---- Fin: FIN_TAP (rf sheet) -> pad (0 dB) -> MM8130 -> DC block -> Fin; Fin* -> DC block -> 51 ohm
    sh.place("RF", "PAT1220-C-0DB", "U24", "PAT1220-C-0DB", PAT, 70, 260, {1: "FIN_TAP", 2: "FIN_PAD", 3: "GND"})
    sh.place("radar", "MM8130-2600", "J23", "MM8130 Fin test", MM8130, 110, 260, {1: "FIN_PAD", 2: "FIN_TP", 3: "GND", 4: "GND", 5: "GND", 6: "GND"})
    c(sh, "C210", "6p8 C0G", 145, 260, "FIN_TP", "FIN_IN", rot=90)
    c(sh, "C211", "6p8 C0G", 145, 285, "FINB_IN", "FINB_T", rot=90); r(sh, "R211", "51", 170, 300, "FINB_T", "GND")
    sh.note("Fin level about -1 dBm typ (datasheet window -5...+5 dBm). U24 is a pad position: 0 dB fitted, up to 3 dB if Fin is too hot.", 40, 240)
    # ---- passive loop filter (primary), loop-open link, Vtune test pad
    sh.note("LOOP FILTER (passive 3rd order, starting values: Icp 2.5 mA, Kvco 110 MHz/V, BW 200 kHz, PM 50 deg; final values from PLLatinum Sim). C0G only.\n"
            "R212 opens the loop: remove it and drive TP200 from a bench supply to characterise the VCO open loop.", 330, 50)
    c(sh, "C212", "1n C0G", 345, 95, "CPOUT", "GND"); r(sh, "R213", "300", 365, 90, "CPOUT", "LF_R2", rot=0); c(sh, "C213", "6n8 C0G", 365, 115, "LF_R2", "GND", C0603)
    r(sh, "R214", "470", 395, 80, "CPOUT", "VTUNE_LF", rot=90); c(sh, "C214", "330p C0G", 420, 95, "VTUNE_LF", "GND")
    r(sh, "R212", "0R", 440, 80, "VTUNE_LF", "VTUNE", rot=90)
    sh.place("Connector", "TestPoint", "TP200", "TP VTUNE", TP, 460, 70, {1: "VTUNE"})
    sh.place("Connector", "TestPoint", "TP201", "TP CPOUT", TP, 345, 70, {1: "CPOUT"})
    # ---- active option (DNP): OPA210 inverting integrator, bias Vcp/2, +10V
    sh.note("ACTIVE OPTION (all DNP): fit U23 and R215-R221, C215-C218; remove C212, R213, C213, R214. Integrator around U23 (R2A/C2A, C1A in the feedback), +IN biased at 2.5 V (mid charge-pump range),\n"
            "output -> R221 (R3 of the post filter) -> VTUNE_LF with C214. The integrator inverts: set the LMX2491 charge-pump polarity accordingly. Needs +10V (U12 on the power sheet).\n"
            "Use a low-noise op-amp (OPA210, 2.2 nV/rtHz), not a TLV271: tune-port noise is not suppressed outside the loop bandwidth. R218/C217/C218/R221 carry the passive starting values as placeholders: redesign in PLLatinum Sim before fitting.", 330, 150)
    r(sh, "R215", "0R DNP", 350, 200, "CPOUT", "OPA_INN", rot=90, dnp=True)
    sh.place("radar", "OPA210", "U23", "OPA210 DNP", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", 420, 210, {3: "OPA_BIAS", 2: "OPA_INN", 6: "OPA_OUT", 7: "+10V", 4: "GND"}, dnp=True)
    c(sh, "C215", "100n DNP", 440, 185, "+10V", "GND")
    r(sh, "R216", "10k DNP", 360, 235, "+5V0", "OPA_BIAS", dnp=True); r(sh, "R217", "10k DNP", 375, 245, "OPA_BIAS", "GND", dnp=True); c(sh, "C216", "100n DNP", 390, 245, "OPA_BIAS", "GND")
    r(sh, "R218", "300 DNP", 420, 250, "OPA_OUT", "OPA_FB", rot=90, dnp=True); c(sh, "C217", "6n8 C0G DNP", 400, 265, "OPA_FB", "OPA_INN", rot=90)
    c(sh, "C218", "1n C0G DNP", 400, 285, "OPA_OUT", "OPA_INN", rot=90)
    r(sh, "R221", "470 DNP", 460, 210, "OPA_OUT", "VTUNE_LF", rot=90, dnp=True)
    # ---- VCO: HMC431 (fitted) | V940ME03-LF (DNP; ROS-5776-119+ until 2026-11-08, relinked in place on the hand-owned sheet), 3 dB pad, MM8130
    sh.note("VCO: HMC431LP4E on +3V0_VCO (datasheet eval board: 4.7 uF + 10 nF at Vcc;\n"
            "RFOUT is AC-coupled inside, R222 is a 0 ohm RF link).\n"
            "Alternative Z-Comm V940ME03-LF (DNP, 2026-11-08; replaces the ROS-5776-119+, NRND): fit U22 and C222,\n"
            "remove U21/R222, switch +3V0_VCO to 5 V on the power sheet (R141). Passive filter: 5.75-5.85 GHz at Vtune\n"
            "1.7-3.4 V (-40..+85 C), Kvco ~85 MHz/V; tune port up to 50 pF (loop filter values: LO_DESIGN_INPUT 3.4).\n"
            "3 dB PAT1220 right after the VCO isolates the HMC431 (return loss 6 dB,\n"
            "pulling 9 MHz pp into 2:1) from W0/PMA3. MM8130 after the pad = VCO test point.", 480, 50)
    sh.place("radar", "HMC431LP4E", "U21", "HMC431LP4E", "Package_DFN_QFN:QFN-24-1EP_4x4mm_P0.5mm_EP2.8x2.8mm", 520, 110,
             {22: "VTUNE", 20: "+3V0_VCO", 16: "HMC_OUT", 15: "GND", 25: "GND"})
    c(sh, "C219", "4u7/10V", 490, 140, "+3V0_VCO", "GND", C0805); c(sh, "C220", "10n", 503, 140, "+3V0_VCO", "GND")
    r(sh, "R222", "0R", 560, 110, "HMC_OUT", "VCO_OUT", rot=90)
    sh.place("radar", "V940ME03-LF", "U22", "V940ME03-LF DNP", "radar:ZComm_MINI-14S-L", 520, 200, {1: "VTUNE", 3: "+3V0_VCO", 2: "ROS_OUT", 4: "GND"}, dnp=True)
    c(sh, "C221", "100n DNP", 490, 230, "+3V0_VCO", "GND"); c(sh, "C222", "6p8 C0G DNP", 560, 200, "ROS_OUT", "VCO_OUT", rot=90)
    sh.place("RF", "PAT1220-C-3DB", "U25", "PAT1220-C-3DB", PAT, 520, 280, {1: "VCO_OUT", 2: "VCO_PAD", 3: "GND"})
    sh.place("radar", "MM8130-2600", "J24", "MM8130 VCO test", MM8130, 560, 280, {1: "VCO_PAD", 2: "VCO_PAD_OUT", 3: "GND", 4: "GND", 5: "GND", 6: "GND"})
    register(project, "pll", sh, "A2", (f"{project} - PLL, loop filter, VCO", "0.1", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- LO RF path: W0, PMA3-T/-L, tap, mute, LPF, W2, outputs (design/LO_DESIGN_INPUT.md 2, 3.5-3.8)
L0402 = "Inductor_SMD:L_0402_1005Metric"
NETTIE = "NetTie:NetTie-2_SMD_Pad0.5mm"
SMA_V = "Connector_Coaxial:SMA_Amphenol_901-144_Vertical"
SMA_E = "radar:Cinch_142-0701-801_EdgeLaunch"

def lo_rf(project):
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "rf")], 5, f"{project}/rf")       # page number 5 (rmi 2, pll 3, power 4): it numbers the #PWR references
    sh.note("RF PATH (design/LO_DESIGN_INPUT.md 2, 3.5-3.8, rev 0.3.4). Levels typ (min VCO power): VCO_PAD_OUT -1 (-4) dBm -> W0 -4.5 (-7.5) -> PMA3 +16 (+13) -> Tx at the SMA +7 (+4), LO1/LO2 +12 (+9.4) dBm.\n"
            "Wilkinson splitters W0 and W2 are printed: each net tie NT30-NT33 stands for one lambda/4 70.7 ohm arm (~7 mm at 5.8 GHz on the chosen stack; draw it as a track between the two nets), R306/R322 = 100 ohm thin-film isolation.\n"
            "PMA3-83LN+ per datasheet Figure 1 (p. 3): RF-IN to GND via L1 18 nH (LQG15HS18NJ02D), optional 100 pF input block; RF-OUT/DC-IN: 100 pF DC block, VDD via L2 39 nH (0402CS-39NXGLW), 10 nF + 10 pF decoupling.\n"
            "Bias +6V0 (switched by GAIN_EN on the power sheet) through a 0 ohm link per stage (current measurement). HSWA2 ports must be at 0 V DC: the PMA3-T output is DC-blocked before the tap.", 15, 15)
    # ---- W0
    sh.place("Device", "NetTie_2", "NT30", "W0 arm T (lambda/4, 70.7 ohm)", NETTIE, 50, 110, {1: "VCO_PAD_OUT", 2: "W0_T"})
    sh.place("Device", "NetTie_2", "NT31", "W0 arm L (lambda/4, 70.7 ohm)", NETTIE, 50, 220, {1: "VCO_PAD_OUT", 2: "W0_L"})
    r(sh, "R306", "100 thin film", 75, 165, "W0_T", "W0_L", rot=0)
    # ---- two PMA3 stages: (tag, ref, arm net, out net, first ref numbers)
    for tag, u, arm, out, y0, n in (("T", "U30", "W0_T", "TXA", 110, 300), ("L", "U31", "W0_L", "LOA", 220, 310)):
        c(sh, f"C{n}", "100p C0G", 95, y0, arm, f"P{tag}_IN", rot=90)
        sh.place("Device", "L", f"L{n}", "18n LQG15HS18NJ02D", L0402, 115, y0 + 20, {1: f"P{tag}_IN", 2: "GND"})
        sh.place("radar", "PMA3-83LN+", u, f"PMA3-83LN+ (PMA3-{tag})", "radar:MCL_DQ1225_QFN-12-1EP_3x3mm", 150, y0,
                 {2: f"P{tag}_IN", 8: f"P{tag}_OUT", 13: "GND", **{k: "GND" for k in (1, 3, 4, 5, 6, 7, 9, 10)}})
        r(sh, f"R{n}", "0R", 150, y0 - 45, "+6V0", f"VDD_{tag}", rot=90, fp="Resistor_SMD:R_0603_1608Metric")
        c(sh, f"C{n + 1}", "10n", 175, y0 - 35, f"VDD_{tag}", "GND"); c(sh, f"C{n + 2}", "10p C0G", 188, y0 - 35, f"VDD_{tag}", "GND")
        sh.place("Device", "L", f"L{n + 1}", "39n 0402CS-39NXGLW", L0402, 200, y0 - 15, {1: f"VDD_{tag}", 2: f"P{tag}_OUT"})
        c(sh, f"C{n + 3}", "100p C0G", 215, y0, f"P{tag}_OUT", out, rot=90)
    # ---- Tx arm: tap -> Fin, MM8130, 6 dB trim, HSWA2 mute, LFCN-6000+, BFCN option, MM8130, edge SMA
    r(sh, "R304", "300 thin film", 240, 80, "TXA", "FIN_TAP", rot=90)
    sh.note("PLL tap: 270-330 ohm thin film from the main line into a short 50 ohm line to FIN_TAP (pll sheet), about -17 dB; tapped before J30 so that probing the PMA3-T output does not unlock the PLL.", 225, 60)
    sh.place("radar", "MM8130-2600", "J30", "MM8130 PMA3-T out", MM8130, 265, 110, {1: "TXA", 2: "TX_MON", 3: "GND", 4: "GND", 5: "GND", 6: "GND"})
    sh.place("RF", "PAT1220-C-6DB", "U33", "PAT1220-C-6DB (Tx trim, 0-10 dB)", PAT, 300, 110, {1: "TX_MON", 2: "HSW_COM", 3: "GND"})
    sh.place("radar", "HSWA2-63DR+", "U32", "HSWA2-63DR+", "radar:MCL_DG983-3_QFN-20-1EP_4x4mm", 345, 110,
             {8: "HSW_COM", 3: "HSW_RF1", 13: "HSW_RF2", 20: "+5V0", 17: "HSW_CTRL1", 16: "TX_ON", **{k: "GND" for k in (1, 2, 4, 5, 6, 7, 9, 10, 11, 12, 14, 15, 18, 19, 21)}})
    c(sh, "C320", "100n", 330, 70, "+5V0", "GND"); c(sh, "C321", "100p C0G", 343, 70, "+5V0", "GND")
    r(sh, "R320", "49.9 DNP", 345, 150, "HSW_RF1", "GND", dnp=True)
    sh.note("Mute: COM -> RF2 when TX_ON is high (Control 2), Control 1 = HSW_CTRL1 (GND via R153 on the power sheet). 'All off' terminates internally in 50 ohm.\n"
            "R320 (DNP 49.9 ohm on RF1) belongs to the complementary-drive option (U18/R152 on the power sheet).", 300, 165)
    sh.place("radar", "LFCN-6000+", "FL30", "LFCN-6000+", "radar:MCL_FV1206_LFCN", 395, 110, {1: "HSW_RF2", 3: "TX_LPF", 2: "GND", 4: "GND"})
    r(sh, "R321", "0R", 430, 100, "TX_LPF", "TX_FILT", rot=90)
    sh.place("radar", "BFCN-5750+", "FL31", "BFCN-5750+ DNP", "radar:MCL_FV1206-4", 430, 135, {1: "TX_LPF", 3: "TX_FILT", 2: "GND", 4: "GND"}, dnp=True)
    sh.note("FL31 (DNP): band-pass option, was for the ROS-5776 F0/2 spur; the V940ME03-LF datasheet gives no F0/2 (2nd harmonic -30 dBc): fit only if needed, remove R321.", 410, 160)
    sh.place("radar", "MM8130-2600", "J31", "MM8130 Tx out", MM8130, 465, 110, {1: "TX_FILT", 2: "TX_OUT", 3: "GND", 4: "GND", 5: "GND", 6: "GND"})
    sh.place("Connector", "Conn_Coaxial", "J35", "TX OUT (Cinch 142-0701-801, edge)", SMA_E, 500, 110, {1: "TX_OUT", 2: "GND"})
    # ---- LO arm: MM8130, W2, MM8130 x2, vertical SMA x2
    sh.place("radar", "MM8130-2600", "J33", "MM8130 PMA3-L out", MM8130, 250, 220, {1: "LOA", 2: "W2_IN", 3: "GND", 4: "GND", 5: "GND", 6: "GND"})
    sh.place("Device", "NetTie_2", "NT32", "W2 arm 1 (lambda/4, 70.7 ohm)", NETTIE, 290, 200, {1: "W2_IN", 2: "W2_1"})
    sh.place("Device", "NetTie_2", "NT33", "W2 arm 2 (lambda/4, 70.7 ohm)", NETTIE, 290, 250, {1: "W2_IN", 2: "W2_2"})
    r(sh, "R322", "100 thin film", 315, 225, "W2_1", "W2_2", rot=0)
    sh.place("radar", "MM8130-2600", "J34", "MM8130 LO1", MM8130, 345, 200, {1: "W2_1", 2: "LO1_OUT", 3: "GND", 4: "GND", 5: "GND", 6: "GND"})
    sh.place("radar", "MM8130-2600", "J36", "MM8130 LO2", MM8130, 345, 250, {1: "W2_2", 2: "LO2_OUT", 3: "GND", 4: "GND", 5: "GND", 6: "GND"})
    sh.place("Connector", "Conn_Coaxial", "J37", "LO1 (Cinch 142-0701-201, vertical)", SMA_V, 385, 200, {1: "LO1_OUT", 2: "GND"})
    sh.place("Connector", "Conn_Coaxial", "J38", "LO2 (Cinch 142-0701-201, vertical)", SMA_V, 385, 250, {1: "LO2_OUT", 2: "GND"})
    sh.note("W2: equal arms and equal paths to LO1/LO2 (symmetric layout). LO1/LO2: vertical SMA jacks right after W2, outside compartment B1 (rev 0.3.2); second source Amphenol 901-144-8RFX.\n"
            "Compartments: A = PLL/VCO (pll sheet), B1 = PMA3-L, W2, LO launches, B2 = PMA3-T, tap, trim, mute, LPF, Tx launch.", 240, 280)
    register(project, "rf", sh, "A2", (f"{project} - RF path", "0.1", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- RF card power (design/RF_DESIGN_INPUT.md 4.8, rev 0.3.4)
R0603 = "Resistor_SMD:R_0603_1608Metric"; R0805 = "Resistor_SMD:R_0805_2012Metric"
TP_RAIL = "TestPoint:TestPoint_Pad_D1.0mm"                       # owner's LO choice (2026-11)
TP_GND = "TestPoint:TestPoint_THTPad_D2.0mm_Drill1.0mm"          # bare GND pads for scope probes, as TP112-TP114 on the LO card

def rf_power(project):
    """Non-RF passives 0603 (owner's LO convention, 2026-11-11); one test point per rail, on the rail side of its 0 ohm link (as on the LO card)."""
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "power")], 5, f"{project}/power")      # page 5 (rmi 2, rf 3, if 4)
    def c6(ref, val, x, y, a, b="GND", fp=None): c(sh, ref, val, x, y, a, b, fp=fp or (C0603 if capcase.violation(val, C0603) is None else None))
    def r6(ref, val, x, y, a, b, **kw): r(sh, ref, val, x, y, a, b, fp=kw.pop("fp", R0603), **kw)
    sh.note("POWER (design/RF_DESIGN_INPUT.md 4.8, rev 0.3.4). Linear regulators only. Only the 5.0 V LDO sits on +6V5 (TPS7A94 5.7 V, TPS22918 5.5 V max).\n"
            "TPS7A4700 ANY-OUT (1.4 V + pins tied to GND, datasheet Table 6-1): 5.0 V = 3P2V + 0P4V, 10 V = 6P4V + 1P6V + 0P4V + 0P2V; unused program pins open. No PG pin on the TPS7A4700.\n"
            "TPS7A94 3.3 V from +5V0 (as LO U13): Vout = 150 uA x R(NR/SS) = 22.1k -> 3.3 V; FB_PG 137k / 10k -> PG at ~89 %; EN_UV tied to IN.\n"
            "RMI_PGOOD = the TPS7A94 PG (open drain, 100k pull-up on the rmi sheet): 3.3 V monitored, +5V0 indirectly (it feeds U12); +10V not monitored (TP).\n"
            "PMA3 bias: two TPS22918 in cascade. U13 (ON = RMI_GPIO5, LNA bias enable) -> +5V0_LNA1 = PMA3 #1 and the input of U14; U14 (ON = RMI_GPIO4, mode: high = sensitive) -> +5V0_LNA2 = PMA3 #2.\n"
            "So PMA3 #2 runs only with GPIO5 AND GPIO4 high, without a gate; both pins have 100k pull-downs on the rmi sheet (unconfigured FPGA = all bias off). Drop: 2 x 52 mOhm x 60 mA = 6 mV.\n"
            "CT 1 nF: rise time ~2.5 ms at 5 V (datasheet 6.6, CL 0.1 uF), limits the inrush into the PMA3 bias decoupling. QOD tied to VOUT: the bias drops within ms when switched off.\n"
            "Each LDO output: 0 ohm link (remove to measure the current), test point on the rail side. Per-stage 0 ohm links at the PMA3s (rf sheet).", 15, 15)
    def anyout(ref, x, y, vin, en, out, vset):
        nets = {15: vin, 16: vin, 13: en, 14: f"NR_{out[:3]}", 1: out, 20: out, 3: out, 7: "GND", 21: "GND", 17: "GND", 18: "GND", 19: "GND"}   # NC 17-19 to GND as on the LO card (2026-11-13)
        left, tied = round((vset - 1.4) * 10), []
        for p in (4, 6, 8, 9, 10, 11, 12):
            if round(ANYOUT[p] * 10) <= left:
                tied.append(p); left -= round(ANYOUT[p] * 10)
        assert left == 0, (ref, vset)
        for p in ANYOUT: nets[p] = "GND" if p in tied else f"{ref}_{ANYOUT_NAME[p]}_NC"
        sh.place("radar", "TPS7A4700", ref, "TPS7A4700RGWR", QFN20_RGW, x, y, nets)
    def link(ref, tp, x, y, a, b):
        r6(ref, "0R", x, y, a, b, rot=90, fp=R0805)
        sh.place("Connector", "TestPoint", tp, f"TP {b}", TP_RAIL, x + 12, y - 12, {1: b})
    # 5.0 V from 6V5: PMA3 bias (through U13/U14) and the 3.3 V LDO
    anyout("U10", 72, 85, "+6V5", "+6V5", "5V0_OUT", 5.0)
    c6("C100", "10u/16V", 25, 110, "+6V5", fp=C0805); c6("C101", "100n", 38, 110, "+6V5"); c6("C102", "1u", 51, 110, "NR_5V0")
    c6("C103", "47u/10V", 95, 115, "5V0_OUT", fp=C1210); c6("C104", "100n", 108, 115, "5V0_OUT")
    link("R100", "TP100", 125, 85, "5V0_OUT", "+5V0")
    pwr_flag(sh, 1, "+5V0", 140, 65)
    pwr_flag(sh, 9, "GND", 25, 65)
    # 10 V from 12 V: OPA1611 and Vref_mid (if sheet)
    anyout("U11", 72, 175, "+12V", "+12V", "10V_OUT", 10.0)
    c6("C105", "10u/25V", 25, 200, "+12V", fp=C1206); c6("C106", "100n", 38, 200, "+12V"); c6("C107", "1u", 51, 200, "NR_10V")
    c6("C108", "47u/16V", 95, 205, "10V_OUT", fp=C1210); c6("C109", "100n", 108, 205, "10V_OUT")
    link("R101", "TP101", 125, 175, "10V_OUT", "+10V")
    pwr_flag(sh, 2, "+10V", 140, 155)
    # 3.3 V TPS7A94 from +5V0: JSW2, EEPROM, TMP117, LED buffers; PG = RMI_PGOOD
    x0, y0 = 215, 85
    sh.place("radar", "TPS7A94", "U12", "TPS7A9401DSCR", "Package_SON:Texas_DSC0010J", x0, y0,
             {1: "+5V0", 2: "+5V0", 3: "+5V0", 9: "3V3_OUT", 10: "3V3_OUT", 8: "3V3_OUT", 7: "NRSS_3V3", 5: "FBPG_3V3", 4: "RMI_PGOOD", 6: "GND", 11: "GND"})
    c6("C120", "10u/10V", x0 - 45, y0 - 10, "+5V0", fp=C0805); c6("C121", "100n", x0 - 32, y0 - 10, "+5V0")
    r6("R120", "22.1k", x0 + 45, y0 + 40, "NRSS_3V3", "GND"); c6("C122", "4u7/10V", x0 + 58, y0 + 40, "NRSS_3V3")
    c6("C123", "10u/10V", x0 + 30, y0 - 25, "3V3_OUT", fp=C0805); c6("C124", "100n", x0 + 43, y0 - 25, "3V3_OUT")
    r6("R121", "137k", x0 + 80, y0 + 30, "3V3_OUT", "FBPG_3V3"); r6("R122", "10k", x0 + 80, y0 + 45, "FBPG_3V3", "GND")
    link("R123", "TP102", x0 + 100, y0, "3V3_OUT", "+3V3")
    pwr_flag(sh, 3, "+3V3", x0 + 115, y0 - 20)
    # PMA3 bias switches (cascade, see the note)
    for i, (u, vin, on, out, n) in enumerate([("U13", "+5V0", "RMI_GPIO5", "+5V0_LNA1", 130), ("U14", "+5V0_LNA1", "RMI_GPIO4", "+5V0_LNA2", 135)]):
        x1, y1 = 215 + 110 * i, 185
        sh.place("radar", "TPS22918", u, "TPS22918DBVR", SOT236, x1, y1, {1: vin, 3: on, 4: f"CT_{u}", 6: out, 5: out, 2: "GND"})
        c6(f"C{n}", "1u", x1 - 30, y1 + 20, vin); c6(f"C{n + 1}", "1n C0G", x1 + 5, y1 + 30, f"CT_{u}")
        c6(f"C{n + 2}", "1u", x1 + 35, y1 + 20, out)
        sh.place("Connector", "TestPoint", f"TP{103 + i}", f"TP {out}", TP_RAIL, x1 + 45, y1 - 12, {1: out})
    # TMP117: card temperature for the gain/phase drift compensation (fitted, owner 2026-11-17)
    sh.place("radar", "TMP117", "U15", "TMP117AIDRVR", "radar:TI_DRV0006B_WSON-6_2x2mm", 150, 232,
             {5: "+3V3", 1: "RMI_I2C_SCL", 6: "RMI_I2C_SDA", 4: "GND", 3: "TMP_ALERT_NC", 2: "GND"})
    c6("C150", "100n", 125, 217, "+3V3")
    sh.note("U15 TMP117 (rev 0.3.4): I2C address 0x48 (ADD0 to GND; the EEPROM is at 0x50), pull-ups on the carrier. ALERT unused (datasheet 8.2.1: may float).\n"
            "Thermal pad left unsoldered (no land in the footprint, datasheet 10.1). Place it near the RF cans, away from the LDOs and the 0 ohm links; C150 at V+.", 100, 252)
    # GND pads for scope probes
    for k in range(3):
        sh.place("Connector", "TestPoint", f"TP{110 + k}", "TP GND", TP_GND, 40 + 20 * k, 255, {1: "GND"}, dnp=True)
    sh.note("TP110-TP112: bare GND pads (DNP, no part) for scope ground clips.", 25, 270)
    register(project, "power", sh, "A3", (f"{project} - power", "0.1", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- RF card RF path (design/RF_DESIGN_INPUT.md 2, 4.1-4.4, 4.6, rev 0.3.4)
SHIELD_FP = "radar:Laird_BMI-S-{}-F"

def rf_rf(project):
    """Sizes as on the LO card (owner, 2026-11-11): parts in the RF line 0402 (DC blocks, chokes), decoupling and the rest 0603."""
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "rf")], 3, f"{project}/rf")       # page 3 (rmi 2, if 4, power 5)
    def c6(ref, val, x, y, a, b="GND", rot=0, dnp=None): c(sh, ref, val, x, y, a, b, fp=C0603, rot=rot, dnp=dnp)
    def c4(ref, val, x, y, a, b, rot=90): c(sh, ref, val, x, y, a, b, fp=C0402, rot=rot)
    sh.note("RF PATH, 1 channel (design/RF_DESIGN_INPUT.md 2, 4.1-4.4, 4.6, rev 0.3.4). Gain: sensitive 33.5 dB (LNA2 in), robust 12.5 dB (bypass); NF 1.9 / 2.0 dB (rf_cascade.py).\n"
            "PMA3-83LN+ at +5 V, 60 mA (datasheet p. 2, VDD +5.0 column), circuit of datasheet Figure 1 as on the LO card: RF-IN to GND via 18 nH (LQG15HS18NJ02D) behind a 100 pF block, RF-OUT/DC-IN via 39 nH (0402CS-39NXGLW) from VDD, 10 nF + 10 pF, 100 pF output block.\n"
            "Bias: +5V0_LNA1 (PMA3 #1, RMI_GPIO5) and +5V0_LNA2 (PMA3 #2, RMI_GPIO5 AND RMI_GPIO4), power sheet; 0 ohm link per stage for the current measurement.\n"
            "JSW2-63DR+ (datasheet truth table): Control high = COM-RF1, low = COM-RF2; Enable high = on. RF1 = LNA2 path, RF2 = bypass, so RMI_GPIO4 high = sensitive on both switches. 1k on Control, Enable and VDD per the datasheet application circuit; ports at 0 V DC (the PMA3 outputs are DC-blocked).\n"
            "LNA2-bypass loop: 22 dB RF1-RF2 isolation per switch, about -23 dB loop gain: no oscillation expected; check S21 in both modes on the bench.", 15, 15)
    # ---- antenna input, PMA3 #1
    sh.place("Connector", "Conn_Coaxial", "J30", "RX IN (Cinch 142-0701-801, edge)", SMA_E, 30, 120, {1: "RX_IN", 2: "GND"})
    sh.place("Device", "D_TVS", "D300", "ESD low-C DNP (part TBD)", "Diode_SMD:D_0402_1005Metric", 75, 145, {1: "RX_IN", 2: "GND"}, rot=90, dnp=True)
    sh.note("D300: footprint for a low-capacitance ESD diode (<= 0.2 pF class at 5.8 GHz), DNP; part to choose. The 18 nH input choke of U30 also gives static a DC path to GND.", 25, 165)
    stages = (("1", "U30", "RX_IN", "P1_IN", "P1_OUT", "LNA1_OUT", "+5V0_LNA1", 300, 85), ("2", "U32", "SW1_RF1", "P2_IN", "P2_OUT", "LNA2_OUT", "+5V0_LNA2", 320, 255))
    for tag, u, src, pin, pout, out, rail, n, x0 in stages:
        y0 = 120 if tag == "1" else 220
        c4(f"C{n}", "100p C0G", x0 - 20, y0, src, pin)
        sh.place("Device", "L", f"L{n}", "18n LQG15HS18NJ02D", L0402, x0, y0 + 20, {1: pin, 2: "GND"})
        sh.place("radar", "PMA3-83LN+", u, f"PMA3-83LN+ (LNA{tag})", "radar:MCL_DQ1225_QFN-12-1EP_3x3mm", x0 + 35, y0,
                 {2: pin, 8: pout, 13: "GND", **{k: "GND" for k in (1, 3, 4, 5, 6, 7, 9, 10)}})
        r(sh, f"R{n}", "0R", x0 + 35, y0 - 45, rail, f"VDD_{tag}", rot=90, fp=R0603)
        c6(f"C{n + 1}", "10n", x0 + 60, y0 - 35, f"VDD_{tag}"); c6(f"C{n + 2}", "10p C0G", x0 + 73, y0 - 35, f"VDD_{tag}")
        sh.place("Device", "L", f"L{n + 1}", "39n 0402CS-39NXGLW", L0402, x0 + 85, y0 - 15, {1: f"VDD_{tag}", 2: pout})
        c4(f"C{n + 3}", "100p C0G", x0 + 100, y0, pout, out)
    sh.place("radar", "MM8130-2600", "J31", "MM8130 LNA1 out", MM8130, 210, 120, {1: "LNA1_OUT", 2: "SW1_COM", 3: "GND", 4: "GND", 5: "GND", 6: "GND"})
    # ---- two JSW2 switches: (ref, COM, RF1, first R/C number, x)
    for u, com, rf1, n, x in (("U31", "SW1_COM", "SW1_RF1", 310, 245), ("U33", "SW2_COM", "LNA2_OUT", 330, 405)):
        t = u[1:]
        sh.place("radar", "JSW2-63DR+", u, "JSW2-63DR+", "radar:MCL_MT1818_QFN-12-1EP_2x2mm", x, 120,
                 {2: com, 11: rf1, 5: "BYPASS", 9: f"VDD_{t}", 7: f"CTRL_{t}", 8: f"EN_{t}", **{k: "GND" for k in (1, 3, 4, 6, 10, 12, 13)}})
        r(sh, f"R{n + 4}", "1k", x - 25, 70, "RMI_GPIO4", f"CTRL_{t}", rot=90, fp=R0603)
        r(sh, f"R{n + 5}", "1k", x, 60, "+3V3", f"EN_{t}", fp=R0603)
        r(sh, f"R{n + 6}", "1k", x + 20, 60, "+3V3", f"VDD_{t}", fp=R0603)
        c6(f"C{n + 7}", "100n DNP", x + 35, 75, f"VDD_{t}")
        pwr_flag(sh, 30 + (n - 310) // 20, f"VDD_{t}", x + 45, 55)        # VDD fed through the 1k only (passive): flag it for ERC
    sh.note("C317 / C337 (DNP): VDD decoupling behind the 1k, not in the datasheet circuit (the switch draws uA); fit if the bench shows supply noise on the RF path.", 230, 40)
    sh.note("BYPASS: direct 50 ohm line RF2 (U31) -> RF2 (U33), short and fenced; its phase is calibrated per mode (no length match to the LNA2 path).", 300, 180)
    # ---- optional band-pass, mixer RF test connector, mixer, LO input
    r(sh, "R340", "0R", 445, 110, "SW2_COM", "RF_FILT", rot=90, fp=R0402)
    sh.place("radar", "BFCN-5750+", "FL340", "BFCN-5750+ DNP", "radar:MCL_FV1206-4", 445, 140, {1: "SW2_COM", 3: "RF_FILT", 2: "GND", 4: "GND"}, dnp=True)
    sh.note("FL340 (DNP) or R340: band-pass option (5650-5850 MHz, 1.85 dB IL), fit after the HackRF site survey; same footprint area, one of the two.", 420, 160)
    sh.place("radar", "MM8130-2600", "J34", "MM8130 mixer RF", MM8130, 480, 120, {1: "RF_FILT", 2: "MIX_RF", 3: "GND", 4: "GND", 5: "GND", 6: "GND"})
    sh.place("radar", "MCA1-60LH+", "U35", "MCA1-60LH+", "radar:MCL_DZ885", 525, 140, {5: "MIX_RF", 10: "MIX_LO", 3: "MIX_IF", **{k: "GND" for k in (1, 2, 4, 6, 7, 8, 9)}})
    sh.place("Connector", "Conn_Coaxial", "J36", "LO IN (Cinch 142-0701-801, edge)", SMA_E, 420, 230, {1: "LO_IN", 2: "GND"})
    sh.place("RF", "PAT1220-C-0DB", "U36", "PAT1220-C-0DB (LO pad, 0-10 dB)", PAT, 470, 230, {1: "LO_IN", 2: "MIX_LO", 3: "GND"})
    sh.note("LO: +12.7 dBm typ (+9.7 min) from the LO card -> ~0.8 dB cable/SMA/trace -> U36 -> mixer LO (level 10, +10 dBm). U36 0 dB by default; fit 1-3 dB if the LO card delivers more.\n"
            "No MM8130 at the mixer LO (rev 0.3.4). MIX_IF (DC-coupled IF port) continues on the if sheet (diplexer).\n"
            "Edge SMAs J30 / J36 on the far short edge with the LO card's J35 launch: 0.90 mm centre pad, In1/In2 cut-back (LO_DESIGN_INPUT.md 5).", 330, 265)
    # ---- shield frames (cover is a separate part: BMI-S-<n>-C)
    for ref, n, what, x in (("SH301", "209", "front: PMA3 #1, JSW2 #1, PMA3 #2", 60), ("SH302", "209", "back: JSW2 #2, BFCN option, mixer, LO pad", 160)):
        sh.place("Device", "RFShield_TwoPieces", ref, f"BMI-S-{n}-F", SHIELD_FP.format(n), x, 330, {1: "GND"})
        sh.note(f"{ref}: {what} (cover BMI-S-{n}-C)", x - 20, 350)
    register(project, "rf", sh, "A2", (f"{project} - RF path", "0.1", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- RF card IF chain (design/RF_DESIGN_INPUT.md 4.4 diplexer, 4.5)
def rf_if(project):
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "if")], 4, f"{project}/if")       # page 4
    def c6(ref, val, x, y, a, b="GND", fp=None, rot=0, dnp=None): c(sh, ref, val, x, y, a, b, fp=fp or C0603, rot=rot, dnp=dnp)
    def r6(ref, val, x, y, a, b, rot=None, fp=R0603, dnp=False): r(sh, ref, val, x, y, a, b, rot=rot, fp=fp, dnp=dnp)
    sh.note("IF CHAIN (design/RF_DESIGN_INPUT.md 4.4, 4.5, rev 0.3.4). Beat band 5 kHz-1.6 MHz; output ground-sensed pseudo-differential: IF1_P = signal, IF1_N = the stage reference.\n"
            "Diplexer at the mixer IF port: C200 100 pF + R200 49.9 ohm to GND terminate LO feedthrough and sum products (>= tens of MHz) in ~50 ohm; FB200 passes the kHz band to the high-impedance input.\n"
            "HPF: C201 47 nF C0G with R201 1.1k to VREF_MID: fc = 1 / (2 pi x 47 nF x (1.1k + ~50 ohm)) = 2.9 kHz (Tx-leak beat ~0.6 kHz; nearest target >= 21 kHz). In the passband R201 sits behind the ~50 ohm source: its noise is divided by ~23.\n"
            "U200 OPA1611 non-inverting, G = 1 + 90.9 / 10.0 = 10.1; R202/R203 low-value for <= 0.4 nV/rtHz. R203 returns through C202 (100 uF) to GND: DC gain 1, so the output sits at VREF_MID (5 V); C202 corner with 10 ohm ~160 Hz nominal (~300-500 Hz after X5R DC-bias derating at 5 V, UNVERIFIED), below the HPF.\n"
            "LPF: R204 100 ohm + C206 330 pF = 4.8 MHz, then R205 49.9 ohm to RMI_IF1_P. IF1_N: VREF_MID through the same network (R208, C209, R209) so both legs have the same source impedance (CMRR at the carrier's difference amplifier).\n"
            "VREF_MID = +10V / 2 (R206/R207 10k), C207 10 uF + C208 100 nF at U200: decouple to the same GND point as C202 and the U200 pin 4.", 15, 15)
    c(sh, "C200", "100p C0G", 50, 100, "MIX_IF", "IF_TERM", fp=C0402, rot=0)
    r(sh, "R200", "49.9", 50, 125, "IF_TERM", "GND", fp=R0402)
    sh.place("Device", "FerriteBead", "FB200", "FB (600R@100MHz, part TBD)", "Inductor_SMD:L_0603_1608Metric", 80, 85, {1: "MIX_IF", 2: "IF_LF"}, rot=90)
    sh.place("Connector", "TestPoint", "TP200", "TP MIX_IF", TP_RAIL, 100, 70, {1: "IF_LF"})
    c6("C201", "47n C0G", 115, 85, "IF_LF", "OPA_IN", fp=C0805, rot=90)
    r6("R201", "1.1k", 135, 110, "OPA_IN", "VREF_MID", rot=0)
    sh.place("radar", "OPA1611", "U200", "OPA1611AID", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", 175, 90,
             {3: "OPA_IN", 2: "OPA_FB", 6: "OPA_OUT", 7: "+10V", 4: "GND", 1: "U200_1_NC", 5: "U200_5_NC", 8: "U200_8_NC"})
    c6("C204", "10u/16V", 160, 45, "+10V", fp=C0805); c6("C205", "100n", 175, 45, "+10V")
    r6("R202", "90.9", 185, 130, "OPA_OUT", "OPA_FB", rot=90)
    c6("C203", "100p C0G DNP", 185, 145, "OPA_OUT", "OPA_FB", rot=90, dnp=True)
    r6("R203", "10.0", 160, 140, "OPA_FB", "OPA_G", rot=90)
    c6("C202", "100u/16V", 140, 160, "OPA_G", fp=C1210)
    sh.note("C203 (DNP): optional feedback capacitor, 100 pF x 90.9 ohm = 17.5 MHz roll-off.", 165, 155)
    sh.place("Connector", "TestPoint", "TP201", "TP OPA_OUT", TP_RAIL, 215, 70, {1: "OPA_OUT"})
    r6("R204", "100 0.1%", 230, 90, "OPA_OUT", "IF_LPF", rot=90)
    c6("C206", "330p C0G", 250, 110, "IF_LPF")
    r6("R205", "49.9 0.1%", 270, 90, "IF_LPF", "RMI_IF1_P", rot=90)
    sh.place("Connector", "TestPoint", "TP202", "TP IF1_P", TP_RAIL, 290, 70, {1: "RMI_IF1_P"})
    # ---- reference
    r6("R206", "10k", 60, 200, "+10V", "VREF_MID"); r6("R207", "10k", 60, 225, "VREF_MID", "GND")
    c6("C207", "10u/16V", 80, 215, "VREF_MID", fp=C0805); c6("C208", "100n", 95, 215, "VREF_MID")
    r6("R208", "100 0.1%", 230, 200, "VREF_MID", "IFN_LPF", rot=90)
    c6("C209", "330p C0G", 250, 220, "IFN_LPF")
    r6("R209", "49.9 0.1%", 270, 200, "IFN_LPF", "RMI_IF1_N", rot=90)
    sh.place("Connector", "TestPoint", "TP203", "TP IF1_N", TP_RAIL, 290, 180, {1: "RMI_IF1_N"})
    # ---- AUX monitor option
    r6("R210", "0R DNP", 230, 245, "OPA_OUT", "RMI_AUX_P", rot=90, dnp=True)
    r6("R211", "0R DNP", 230, 262, "VREF_MID", "RMI_AUX_N", rot=90, dnp=True)
    sh.note("R210/R211 (DNP): stage-1 output and reference onto the RMI AUX pair for scope monitoring on the carrier side.", 200, 272)
    sh.place("Device", "RFShield_TwoPieces", "SH201", "BMI-S-203-F", SHIELD_FP.format("203"), 340, 120, {1: "GND"})
    sh.note("SH201: IF can (diplexer, U200; cover BMI-S-203-C), >= 3 mm from the RF cans.", 320, 140)
    register(project, "if", sh, "A3", (f"{project} - IF chain", "0.1", "generated by hw/tools/gen_projects.py"))
    return sh

# ---------------------------------------------------------------- placeholder sheets (notes only)
def placeholder(project, name, title, text, paper="A3"):
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", name)], 0, f"{project}/{name}")
    sh.note(title + "\n\n" + text, 15, 20)
    register(project, name, sh, paper, (f"{project} - {title}", "0.0", "placeholder: notes only, draw this sheet"))

def root_sheet(project, sheets, title):
    """sheets: list of (name, description); the top-level sheet is built by finalize_all() once the hierarchical nets are known."""
    REG.setdefault(project, {"sheets": {}, "root": None})["root"] = (sheets, title)

# ---------------------------------------------------------------- registry, net classification and top-level sheet
REG = {}
def register(project, name, sh, paper, tb):
    REG.setdefault(project, {"sheets": {}, "root": None})["sheets"][name] = (sh, paper, tb)

def slot_instance_dims(name, desc, inst, hier):
    """Sheet symbol of one instance of the reused slot sheet: scalar pins on the left, in groups (RMI, IF, REF), each routed to the parent's net names:
    J<k>.<member> bus members (the J<k>{RMI} / J<k>{IF} buses go to the fpga / afe sheets), REF_P/N to the clocks sheet (J1 only, else no-connect)."""
    k = inst["k"]
    pins = []
    for m in SLOT_SER + SLOT_DIRECT: pins.append((m, hier[m], "L", ("conn", f"J{k}.{m}")))
    pins.append((None, None, "L"))
    for m in SLOT_IF: pins.append((m, hier[m], "L", ("conn", f"J{k}.{m}")))
    pins.append((None, None, "L"))
    for m in ("REF_P", "REF_N"): pins.append((m, hier[m], "L", ("conn", f"J1_{m}") if k == 1 else ("nc",)))
    pins.append((None, None, "L"))
    for m, rail in (("IN_6V5", "+6V5"), ("IN_12V", "+12V")): pins.append((m, hier[m], "L", ("conn", rail)))     # rails: power symbols on the root sheet
    h = round(2.54 * (len(pins) + 3) / 2.54) * 2.54
    lc = max(len(p[0]) for p in pins if p[0])
    w = max(71.12, round((lc * 2 * 1.3 + 12) / 2.54) * 2.54)
    return (name, desc, pins, w, h, 52.0, 8.0, inst)

def build_root(project, sheets, title, hier_by_sheet):
    from kicad_gen import PAPERS
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [], 1, project)
    sh.uuid = root
    sh.note(title + "\nGenerated scaffold. Global labels carry power rails shared by several sheets; every other cross-sheet net is a hierarchical label on the child sheet with a matching sheet pin here, joined at this level by net labels. Conventions: hw/README.md.", 15, 15, 2.0)
    dims = []
    for i, ent in enumerate(sheets):
        name, desc = ent[:2]
        inst = ent[2] if len(ent) > 2 else None
        if inst:
            dims.append(slot_instance_dims(name, desc, inst, hier_by_sheet[inst["of"]]))
            continue
        pins = [(net, shape, "L" if shape in ("input", "passive") else "R") for net, shape in sorted(hier_by_sheet.get(name, {}).items())]
        if abs(sum(p[2] == "L" for p in pins) - sum(p[2] == "R" for p in pins)) > 8:      # too lopsided: split the pins evenly (inputs first on the left)
            order = {"input": 0, "passive": 1, "bidirectional": 2, "output": 3}
            srt = sorted(hier_by_sheet[name].items(), key=lambda kv: (order[kv[1]], kv[0]))
            half = (len(srt) + 1) // 2
            pins = [(net, shape, "L" if i2 < half else "R") for i2, (net, shape) in enumerate(srt)]
        nl, nr = sum(p[2] == "L" for p in pins), sum(p[2] == "R" for p in pins)
        h = round(max(30.48, 2.54 * (max(nl, nr) + 3)) / 2.54) * 2.54
        lc = max([len(p[0]) for p in pins if p[2] == "L"] + [0]); rc = max([len(p[0]) for p in pins if p[2] == "R"] + [0])
        lw = lc * 1.25 + 8; rw = rc * 1.25 + 8
        w = max(71.12, round(((lc + rc) * 1.3 + 12) / 2.54) * 2.54)       # pin names are drawn inside the box
        dims.append((name, desc, pins, w, h, lw, rw, None))
    def layout(wrap):
        x = 30.48; y = 60.96; row_h = 0; maxx = 0; out = []
        for name, desc, pins, w, h, lw, rw, inst in dims:
            if x + lw + w + rw > wrap and x > 40:
                x = 30.48; y = round((y + row_h + 30) / 2.54) * 2.54; row_h = 0
            px = round((x + lw) / 2.54) * 2.54
            out.append((name, desc, pins, px, y, w, h, inst))
            x = px + w + rw + 20; row_h = max(row_h, h + 12); maxx = max(maxx, x)
        return out, maxx, y + row_h + 30
    for paper, (pw, ph) in PAPERS:
        placed, maxx, maxy = layout(pw - 60)
        if maxx < pw - 20 and maxy < ph - 30: break
    for i, (name, desc, pins, px, y, w, h, inst) in enumerate(placed):
        sh.sheet_symbol(name, f"{inst['file'] if inst else name}.kicad_sch", px, y, w, h, i + 2, project, root, pins)
        sh.note(desc, px, y + h + 6, 1.0)
    if any(len(e) > 2 for e in sheets):                            # the slot sheet is reused: one flag per shared rail here (a flag inside it would repeat per instance and conflict)
        pwr_flag(sh, 71, "+6V5", 230, 36); pwr_flag(sh, 72, "+12V", 250, 36)
    sh.finalize(lambda n: "local", defaultdict(bool))              # buses from the routed pins of the reused sheet instances
    return sh, paper, (title, "0.1", "scaffold generated by hw/tools/gen_projects.py")

OVERLAP_COUNT = {}
def finalize_all():
    for project, d in REG.items():
        sheets = d["sheets"]
        use = defaultdict(set); use_bus = defaultdict(set)
        for name, (sh, _, _) in sheets.items():
            for c in sh.conns:
                use[c["net"]].add(name)
                b = busdefs.bus_of(c["net"])
                if b: use_bus[b].add(name)
            for e in sh.ext_hier: use[e[0]].add(name)      # explicitly placed hierarchical labels
        bus_cross = defaultdict(bool, {b: len(v) > 1 for b, v in use_bus.items()})
        for j in ("J1", "J2", "J3"):                           # the slot sheet is reused: its side of these buses is drawn on the root sheet
            for alias in ("RMI", "IF"): bus_cross[(j, alias)] = True
        def kind_of(net):
            if net in ("J1_REF_P", "J1_REF_N"): return "hier"   # clocks -> root -> slot_J1
            if len(use[net]) > 1:
                return "global" if (POWER_RE.match(net) or net in GLOBAL_EXTRA) else "hier"
            return "local"
        hier_by_sheet = {}
        for name, (sh, paper, tb) in sheets.items():
            hier_by_sheet[name] = sh.finalize(kind_of, bus_cross)
            if getattr(sh, "stats", [0, 0])[0]: print(f"  {project}/{name}: {sh.stats[1]} of {sh.stats[0]} small two-pin nets drawn as plain wires")
            ov = sh.overlaps()
            if ov:
                print(f"  {project}/{name}: {len(ov)} overlaps")
                if os.environ.get("OVERLAPS"):
                    for ka, oa, kb, ob, (x, y) in ov: print(f"      {ka} {oa} x {kb} {ob} at ({x}, {y})")
            OVERLAP_COUNT[f"{project}/{name}"] = len(ov)
            if (project, name) in HAND_OWNED: print(f"  {project}/{name}: hand-owned, not written"); continue
            if ONLY and name not in ONLY: continue
            open(f"{HW}/{project}/{name}.kicad_sch", "w").write(sh.text(paper, tb))
        if d["root"] and not ONLY and project not in HAND_ROOT:
            rsh, rpaper, rtb = build_root(project, d["root"][0], d["root"][1], hier_by_sheet)
            open(f"{HW}/{project}/{project}.kicad_sch", "w").write(rsh.text(rpaper, rtb))
        print(f"{project}: hierarchical nets per sheet:", {k: len(v) for k, v in hier_by_sheet.items() if v})

# sheets (and the project file) edited by hand in KiCad: still built in memory so the root sheet pins can be generated, never written
HAND_OWNED = {("radar_carrier", n) for n in ("power", "clocks", "afe", "slot", "usb", "eth", "fpga", "ui")} | {("radar_lo", n) for n in ("rmi", "power", "pll", "rf")} | {("radar_rf", n) for n in ("rmi", "power", "rf", "if")} | {("radar_minicarrier", n) for n in ("power", "card", "esp", "mcu")}   # radar_rf: rmi/power since 2026-11-18 (placement and wiring transplanted from the LO sheets), rf/if since 2026-11-18 (owner edits; if: U200 on the stock op-amp symbol); radar_lo: rmi since 2026-11-05, power/pll/rf since 2026-11-06 (owner review edits; rf: J31/J34/J36 removed, pll: J22/R204 removed)        # usb/eth/fpga/ui since 2026-10-16 (label types and names fixed by text edit)   # radar_minicarrier: power since 2026-12-10 (owner layout edits), card/esp/mcu since 2026-12-20 (layout complete, owner)
HAND_ROOT = {"radar_carrier", "radar_lo", "radar_rf", "radar_minicarrier"}      # the root sheet carries the sheet-pin types and the UART label swap of 2026-10-16: not written either; radar_lo: owner's KiCad 10 root (2026-11-17, found when a regeneration rewrote it); radar_minicarrier: 2026-12-20 (layout complete)
ONLY = set(filter(None, os.environ.get("ONLY", "").split(",")))      # ONLY=usb,eth: write just these sheets (never the root sheet); empty = all
HAND_PROJECTS = {"radar_carrier", "radar_lo", "radar_rf"}   # .kicad_pro and the sym-/fp-lib-tables kept (the user's settings, board rules from gen_pcb_mezz.py since 2026-11-05; lib tables since 2026-11-17)

def mk(project):
    os.makedirs(f"{HW}/{project}", exist_ok=True)
    pro = f"{HW}/{project}/{project}.kicad_pro"
    files = [pro, f"{HW}/{project}/fp-lib-table", f"{HW}/{project}/sym-lib-table"]      # lib tables too: the owner edits them (radar_lo fp-lib-table, 2026-11-17)
    keep = {f: open(f).read() for f in files if os.path.exists(f)} if project in HAND_PROJECTS else {}
    write_project(f"{HW}/{project}", project)
    for f, t in keep.items(): open(f, "w").write(t)

# ================================================================= LO
mk("radar_lo")
mezz_rmi("radar_lo", "lo", [("SPI_CS0_N", "up"), ("SPI_CS1_N", "up"), ("GPIO2", "up"), ("GPIO4", "down"), ("GPIO5", "down")], ["RMI_GPIO3", "RMI_GPIO1"], led2_fit=0, led2_what="PLL lock")     # D2 = lock (owner, 2026-11-05)
lo_pll("radar_lo")
lo_rf("radar_lo")
lo_power("radar_lo")
root_sheet("radar_lo", [("rmi", "RMI header, ID EEPROM, power entry, safe-default pulls (generated)"),
                         ("pll", "reference input, LMX2491, loop filter, HMC431 / V940ME03-LF, 3 dB pad (generated)"),
                         ("rf", "W0, PMA3 x2, tap, trim, mute, LPF, W2, TX/LO outputs (generated)"),
                         ("power", "LDOs, Tx interlock (generated)")], "radar_lo: LO mezzanine, 95 x 65 mm (design/LO_DESIGN_INPUT.md rev 0.3.3)")

# ================================================================= RF
mk("radar_rf")
mezz_rmi("radar_rf", "rf", [("SPI_CS0_N", "up"), ("SPI_CS1_N", "up"), ("GPIO4", "down"), ("GPIO5", "down")], ["RMI_GPIO4", "RMI_GPIO0"], led2_fit=0, led2_what="sensitive mode",
         lo_sizes=True, unused=("SPI_SCLK", "SPI_MOSI", "SPI_MISO", "GPIO1", "GPIO2", "GPIO3", "REF_P", "REF_N", "IF2_P", "IF2_N"))   # RF rev 0.3.4: D2 = mode (agent default, owner to review)
rf_rf("radar_rf")
rf_if("radar_rf")
rf_power("radar_rf")
root_sheet("radar_rf", [("rmi", "RMI header, ID EEPROM, power entry, safe-default pulls (generated)"),
                         ("rf", "PMA3 x2, JSW2 x2, BFCN option, MCA1-60LH+, LO input (generated)"),
                         ("if", "diplexer, OPA1611, ground-sensed IF pair (generated)"),
                         ("power", "LDOs, PMA3 bias switches, TMP117 (generated)")], "radar_rf: 1-channel RF card, 95 x 65 mm (design/RF_DESIGN_INPUT.md rev 0.3.4)")

# ================================================================= carrier
mk("radar_carrier")
carrier_slot("radar_carrier")
carrier_ui("radar_carrier")
carrier_power("radar_carrier")
carrier_clocks("radar_carrier")
carrier_afe("radar_carrier")
carrier_fpga("radar_carrier")
carrier_usb("radar_carrier")
carrier_eth("radar_carrier")
# FROZEN slot descriptions (pre-rev-0.4.22: J1 = LO); the carrier root is hand-owned (HAND_ROOT), see the note above SLOT_NAMES
root_sheet("radar_carrier", [("slot_J1", "RMI socket J1 (LO): series R, pull-ups, ferrite + caps; REF_P/N wired (generated, shared file slot.kicad_sch)", dict(of="slot", file="slot", k=1)),
                              ("slot_J2", "RMI socket J2 (RF1): same sheet as J1, REF_P/N unconnected", dict(of="slot", file="slot", k=2)),
                              ("slot_J3", "RMI socket J3 (RF2): same sheet as J1, REF_P/N unconnected", dict(of="slot", file="slot", k=3)),
                              ("ui", "3 status LEDs + reset button (generated)"),
                              ("power", "12 V in, eFuse/bypass, LM53603 6V5 (part 1, generated); rest notes"),
                              ("clocks", "XO, AD9508 pin-strapped, REF/clock outputs (generated)"),
                              ("afe", "AFE5801, IF input network, SDOUT level shifter (generated)"),
                              ("fpga", "i9 SODIMM socket with the pin assignment (generated)"),
                              ("usb", "USB-C, FT2232H JTAG/UART, module JTAG pogo landing (generated)"),
                              ("eth", "2 magjacks (second DNP), centre-tap options, LEDs (generated)")], "radar_carrier: digitiser carrier, ~220 x 165 mm (design/CARRIER_DESIGN_INPUT.md rev 0.4)")

# ================================================================= mini-carrier (design/MINI_CARRIER_DESIGN_INPUT.md rev 0.1, 2026-12-08)
# Hand assembly: 0805 passives (owner), larger where the case rule or the voltage asks for it.
R0805, C1210, C1206 = "Resistor_SMD:R_0805_2012Metric", "Capacitor_SMD:C_1210_3225Metric", "Capacitor_SMD:C_1206_3216Metric"
MC = "radar_minicarrier"
MC_CARD_DIG = ["SPI_CS0_N", "SPI_CS1_N", "SPI_MISO", "SPI_MOSI", "SPI_SCLK", "GPIO0", "GPIO1", "GPIO2", "GPIO3", "GPIO4", "GPIO5",
               "I2C_SCL", "I2C_SDA", "PGOOD", "PRSNT_N"]

def _mc_r(sh, ref, val, x, y, a, b, rot=None, fp=R0805, **kw): r(sh, ref, val, x, y, a, b, rot=rot, fp=fp, **kw)
def _mc_c(sh, ref, val, x, y, a, b="GND", fp=C0805, **kw): c(sh, ref, val, x, y, a, b, fp=fp, **kw)
def _mc_tp(sh, ref, net, x, y): sh.place("Connector", "TestPoint", ref, f"TP {net}", "TestPoint:TestPoint_Loop_D2.50mm_Drill1.0mm", x, y, {1: net})

def mc_power(project):
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "power")], 2, f"{project}/power")
    R, C, TP = (lambda *a, **k: _mc_r(sh, *a, **k)), (lambda *a, **k: _mc_c(sh, *a, **k)), (lambda *a: _mc_tp(sh, *a))
    sh.note("POWER (design/MINI_CARRIER_DESIGN_INPUT.md section 2). 12 V in -> TPS25921A eFuse (E24 near the carrier values: OVP 15.1 V, UVLO 8.9 V, ILIM 150k = 1.57 A typ)\n"
            "-> BUCK1 TPS54231 8.0 V -> MIC29302 6V5 (DAC trim 5.95-6.99 V) and BUCK2 TPS54231 5.0 V -> MCP1802 +3V3, TPS73633 +3V3_A, SS14 -> DevKit 5V.\n"
            "Card rails: shunt (always-powered side) -> MCP6C04 x100 -> IRLML6402 (VGS max +-8 V: gate dividers 10k/2.2k (6V5), 10k/12k (12V)) -> PTC -> card.\n"
            "TPS54231 compensation (SLUS851D eq. 19-27): fco 18 kHz, PM 60 deg; 8.13 V / 5.16 V, RZ 36k / 22k, CZ 2n2, CP 56p, PM >= 60 deg (design input section 2).", 15, 15)
    # input: placement and wiring copied from the carrier power sheet (J80/J81, D80, C800, C885, R870-R873, U93, C884, C810 at the owner's
    # coordinates, owner's request 2026-12-10). Left out: R805 (eFuse bypass), C801, C882, C811. Added in the same style: R5, TP1, the +12V symbol.
    W = lambda *pts: [sh.wire(p0[0], p0[1], p1[0], p1[1], "") for p0, p1 in zip(pts, pts[1:])]
    P = lambda *a, **k: sh.place(*a, label_pins=False, snap=False, **k)
    P("Connector", "Barrel_Jack", "J1", "DC 5.5/2.1", "Connector_BarrelJack:BarrelJack_Horizontal", 39.37, 78.74, {1: "", 2: ""}, text_off=((-1.3, -8.89), (-6.0, -6.35)))
    P("Connector", "Screw_Terminal_01x02", "J2", "DG301-5.0-02P", "TerminalBlock_Phoenix:TerminalBlock_Phoenix_PT-1,5-2-5.0-H_1x02_P5.00mm_Horizontal",
      41.91, 92.71, {1: "", 2: ""}, mirror="y", text_off=((-2.54, 0), (-2.54, 2.54)))
    P("Device", "D_Zener", "D1", "SMBJ15A", "Diode_SMD:D_SMB", 68.58, 88.9, {1: "", 2: ""}, rot=270, text_off=((2.54, -1.27), (2.54, 1.27)))          # as the carrier D80
    P("Device", "C_Polarized", "C1", "100u/63V", "Capacitor_THT:CP_Radial_D10.0mm_P5.00mm", 82.55, 88.9, {1: "", 2: ""}, text_off=((3.81, -2.16), (3.81, 0.38)))
    P("Device", "C", "C2", "100n", C0805, 154.94, 85.09, {1: "", 2: ""}, text_off=((3.81, -1.27), (3.81, 1.27)))                                       # carrier C885
    P("Device", "R", "R1", "430k", R0805, 139.7, 88.9, {1: "", 2: ""}, text_off=((2.54, -1.27), (2.54, 1.27))); P("Device", "R", "R2", "33k", R0805, 139.7, 99.06, {1: "", 2: ""}, text_off=((2.54, -1.27), (2.54, 1.27)))
    P("Device", "R", "R3", "47k", R0805, 139.7, 109.22, {1: "", 2: ""}, text_off=((2.54, -1.27), (2.54, 1.27)))
    P("radar", "TPS25921A", "U1", "TPS25921ADR", SOIC8, 177.8, 99.06, {k: "" for k in range(1, 9)}, text_off=((-1.3, -13.97), (-7.0, -11.43)))
    P("Device", "C", "C3", "2n2 C0G", C0805, 195.58, 107.95, {1: "", 2: ""}, text_off=((3.81, -1.27), (3.81, 1.27))); P("Device", "R", "R4", "150k", R0805, 208.28, 107.95, {1: "", 2: ""}, text_off=((2.54, -1.27), (2.54, 1.27)))
    P("Device", "R", "R5", "10k", R0805, 193.04, 88.9, {1: "", 2: ""}, text_off=((2.54, -1.27), (2.54, 1.27)))                                         # FLT pull-up (the carrier's is elsewhere)
    P("Device", "C", "C4", "10u/50V", C1210, 241.3, 107.95, {1: "", 2: ""}, text_off=((3.81, -1.27), (3.81, 1.27)))                                    # carrier C810
    P("Connector", "TestPoint", "TP1", "TP +12V", "TestPoint:TestPoint_Loop_D2.50mm_Drill1.0mm", 228.6, 76.2, {1: ""})
    # 12V_RAW: jack, terminal, TVS, bulk cap, divider top, C2, eFuse IN
    W((46.99, 76.2), (54.61, 76.2), (68.58, 76.2), (82.55, 76.2), (92.71, 76.2), (139.7, 76.2), (154.94, 76.2), (165.1, 76.2), (165.1, 96.52), (167.64, 96.52))
    W((54.61, 92.71), (54.61, 76.2)); W((46.99, 92.71), (54.61, 92.71)); W((54.61, 73.66), (54.61, 76.2))
    W((68.58, 76.2), (68.58, 85.09)); W((82.55, 76.2), (82.55, 85.09)); W((139.7, 76.2), (139.7, 85.09)); W((154.94, 76.2), (154.94, 81.28))
    for x_ in (54.61, 68.58, 82.55, 139.7, 154.94): sh.junction(x_, 76.2)
    sh.power("12V_RAW", 92.71, 76.2, 180)          # the carrier has a net label here; on this board 12V_RAW is a rail (buck EN dividers), so a power symbol
    P("power", "PWR_FLAG", "#FLG01", "PWR_FLAG", "", 54.61, 73.66, {1: ""})
    # GND: jack/terminal returns, TVS, bulk cap
    W((46.99, 81.28), (50.8, 81.28), (50.8, 95.25), (50.8, 101.6)); W((46.99, 95.25), (50.8, 95.25)); sh.junction(50.8, 95.25)
    W((68.58, 92.71), (68.58, 101.6)); W((82.55, 92.71), (82.55, 101.6))
    for x_ in (50.8, 68.58, 82.55): sh.gnd(x_, 101.6)
    sh.gnd(154.94, 88.9); P("power", "PWR_FLAG", "#FLG02", "PWR_FLAG", "", 88.9, 58.42, {1: ""}); sh.gnd(88.9, 58.42)
    # divider -> ENUV / OVP (labels as on the carrier)
    W((139.7, 92.71), (139.7, 95.25)); W((139.7, 93.98), (152.4, 93.98), (152.4, 99.06), (167.64, 99.06)); sh.junction(139.7, 93.98)
    W((139.7, 102.87), (139.7, 105.41)); W((139.7, 104.14), (152.4, 104.14), (152.4, 101.6), (167.64, 101.6)); sh.junction(139.7, 104.14)
    W((139.7, 113.03), (139.7, 114.3)); sh.gnd(139.7, 114.3)
    sh.local_label("EFUSE_ENUV", 166.37, 99.06, 180); sh.local_label("EFUSE_OVP", 166.37, 101.6, 180)
    # eFuse right side: GND, SS, ILIM, FLT (+ pull-up), OUT -> +12V
    W((177.8, 114.3), (177.8, 110.49)); sh.gnd(177.8, 114.3)
    W((187.96, 102.87), (195.58, 102.87), (195.58, 104.14)); W((195.58, 114.3), (195.58, 111.76)); sh.gnd(195.58, 114.3)
    W((187.96, 100.33), (208.28, 100.33), (208.28, 104.14)); W((208.28, 114.3), (208.28, 111.76)); sh.gnd(208.28, 114.3)
    W((187.96, 97.79), (193.04, 97.79), (198.12, 97.79)); W((193.04, 92.71), (193.04, 97.79)); sh.junction(193.04, 97.79)
    sh.power("+3V3", 193.04, 85.09, 180)
    sh.hier_label("EFUSE_FLT", 198.12, 97.79, 0, "output")
    W((187.96, 95.25), (203.2, 95.25), (203.2, 76.2), (228.6, 76.2), (241.3, 76.2), (254.0, 76.2)); W((241.3, 76.2), (241.3, 104.14))
    sh.junction(228.6, 76.2); sh.junction(241.3, 76.2)
    W((241.3, 114.3), (241.3, 111.76)); sh.gnd(241.3, 114.3)
    sh.power("+12V", 254.0, 76.2, 180)
    # bucks: (ref, y, out net, R5, R6, RZ, Cout value, prefix). Compensation from SLUS851D eq. 19-27 (design input section 2):
    # E24 values the owner has (8.13 V / 5.16 V); fco 17 / 14 kHz, PM >= 60 deg for Co(eff) 20-44 uF (2 x 22 uF/25 V X7R); CZ 2n2 and CP 56p on both.
    for i, (u, y, out, r5, r6, rz, cout, pfx) in enumerate([("U2", 160, "+8V0", "22k", "2.4k", "36k", "22u/25V", "B1"), ("U3", 240, "+5V0", "12k", "2.2k", "22k", "22u/25V", "B2")]):
        x = 60; n0 = 10 + 20 * i
        sh.place("radar", "TPS54231", u, "TPS54231D", SOIC8, x + 40, y,
                 {2: "+12V", 3: f"{pfx}_EN", 4: f"{pfx}_SS", 1: f"{pfx}_BOOT", 8: f"{pfx}_PH", 5: f"{pfx}_FB", 6: f"{pfx}_COMP", 7: "GND"})
        C(f"C{n0}", "10u/50V", x - 20, y, "+12V", fp=C1210); C(f"C{n0 + 1}", "10u/50V", x - 8, y, "+12V", fp=C1210); C(f"C{n0 + 2}", "10n", x + 4, y + 20, "+12V")
        R(f"R{n0}", "240k", x + 5, y - 20, "+12V", f"{pfx}_EN", rot=0); R(f"R{n0 + 1}", "47k", x + 15, y + 25, f"{pfx}_EN", "GND")
        C(f"C{n0 + 3}", "15n", x + 25, y + 25, f"{pfx}_SS")
        C(f"C{n0 + 4}", "100n", x + 75, y - 25, f"{pfx}_BOOT", f"{pfx}_PH", rot=90)
        sh.place("Device", "L", f"L{1 + i}", "22u", "Inductor_SMD:L_7.3x7.3_H4.5", x + 95, y - 5, {1: f"{pfx}_PH", 2: out}, rot=90)
        sh.place("Device", "D_Schottky", f"D{2 + i}", "SS24", "Diode_SMD:D_SMA", x + 82, y + 15, {1: f"{pfx}_PH", 2: "GND"}, rot=90)
        C(f"C{n0 + 5}", cout, x + 112, y + 10, out, fp=C1210); C(f"C{n0 + 6}", cout, x + 124, y + 10, out, fp=C1210)
        R(f"R{n0 + 2}", r5, x + 140, y, out, f"{pfx}_FB", rot=0); R(f"R{n0 + 3}", r6, x + 140, y + 20, f"{pfx}_FB", "GND")
        R(f"R{n0 + 4}", rz, x + 60, y + 35, f"{pfx}_COMP", f"{pfx}_CZ", rot=0); C(f"C{n0 + 7}", "2n2 C0G", x + 72, y + 45, f"{pfx}_CZ")
        C(f"C{n0 + 8}", "56p C0G", x + 84, y + 45, f"{pfx}_COMP")
        TP(f"TP{2 + i}", out, x + 150, y - 20)
        pwr_flag(sh, 3 + i, out, x + 112, y - 15)
    # 6V5 regulator with DAC trim
    x, y = 270, 160
    sh.place("Regulator_Linear", "MIC29302WU", "U4", "MIC29302WU (UMW)", "Package_TO_SOT_SMD:TO-263-5_TabPin3", x, y,
             {1: "LDO_EN", 2: "+8V0", 3: "GND", 4: "+6V5_REG", 5: "LDO_ADJ"})
    R("R50", "10k", x - 25, y - 20, "+8V0", "LDO_EN", rot=0)
    C("C50", "10u/16V", x - 35, y + 15, "+8V0", fp=C1206)
    R("R51", "43k", x + 30, y + 15, "+6V5_REG", "LDO_ADJ"); R("R52", "10k", x + 30, y + 35, "LDO_ADJ", "GND")
    R("R53", "100k", x + 15, y + 50, "TRIM_6V5", "LDO_ADJ", rot=0)
    C("C51", "22u/25V", x + 45, y - 5, "+6V5_REG", fp=C1210); C("C52", "100n", x + 57, y - 5, "+6V5_REG")
    TP("TP4", "+6V5_REG", x + 65, y - 20)
    sh.note("6V5 = 1.24 V x (1 + 43k/10k) = 6.57 V; TRIM_6V5 (STM32 DAC1_OUT1, 0-2.48 V) via 100k: -/+0.53 V -> 6.04-7.10 V (DAC high-Z = 6.57 V).", x - 40, y + 65)
    # 3V3 digital, 3V3 analog, DevKit 5V
    x, y = 270, 245
    sh.place("Regulator_Linear", "MCP1802x-xx02xOT", "U5", "MCP1802T-3302I/OT", SOT235, x, y, {1: "+5V0", 2: "GND", 3: "+5V0", 4: "U5_NC", 5: "+3V3"})
    C("C53", "1u", x - 20, y + 10, "+5V0"); C("C54", "1u", x + 20, y + 10, "+3V3"); TP("TP5", "+3V3", x + 30, y - 10)
    x2 = x + 70
    sh.place("radar", "TPS736xxDCQ", "U6", "TPS73633DCQR", "Package_TO_SOT_SMD:SOT-223-6", x2, y, {1: "+5V0", 5: "+5V0", 2: "+3V3_A", 4: "NR_3V3A", 3: "GND", 6: "GND"})
    C("C55", "4u7/25V", x2 - 22, y + 15, "+5V0", fp=C1206); C("C56", "4u7/25V", x2 + 25, y + 15, "+3V3_A", fp=C1206); C("C57", "100n", x2 + 15, y + 30, "NR_3V3A"); TP("TP6", "+3V3_A", x2 + 30, y - 10)
    sh.place("Device", "D_Schottky", "D4", "SS14", "Diode_SMD:D_SMA", x, y + 40, {2: "+5V0", 1: "+5V0_DK"}, rot=180)
    pwr_flag(sh, 12, "+5V0_DK", x + 20, y + 50)
    # power LEDs
    for k, (rail, rv, col) in enumerate([("+5V0", "1k", "green"), ("+3V3", "1k", "green")]):
        R(f"R{54 + k}", rv, 370 + 15 * k, 160, rail, f"LED_{rail[1:]}")
        sh.place("Device", "LED", f"D{5 + k}", col, "LED_SMD:LED_0805_2012Metric", 370 + 15 * k, 178, {2: f"LED_{rail[1:]}", 1: "GND"}, rot=90)
    # card rails
    for i, (rail, src, sh_val, sh_fp, rg2, ptc, rled, vtop, vbot, n0) in enumerate([
            ("6V5", "+6V5_REG", "10m 1% 2W", "Resistor_SMD:R_2512_6332Metric", "2.2k", "MF-MSMF110/16-2", "2.2k", "100k", "33k", 60),
            ("12V", "+12V", "0.56R 1%", "Resistor_SMD:R_1206_3216Metric", "12k", "MF-MSMF020-2", "4.7k", "100k", "22k", 80)]):
        y = 330; x = 40 + 290 * i
        sns, sw, gate, drv = f"SNS_{rail}", f"SW_{rail}", f"GATE_{rail}", f"DRV_{rail}"      # not "6V5_...": busdefs.RAIL_RE would make them rails
        R(f"R{n0}", sh_val, x + 20, y, src, sns, rot=90, fp=sh_fp)
        sh.place("radar", "MCP6C04", f"U{7 + i}", "MCP6C04T-100E/CHY", "Package_TO_SOT_SMD:SOT-23-6", x + 25, y + 40,
                 {3: src, 4: sns, 5: "GND", 1: f"I{rail}_RAW", 6: "+3V3_A", 2: "GND"})
        C(f"C{n0}", "100n", x + 45, y + 25, "+3V3_A")
        R(f"R{n0 + 1}", "1k", x + 60, y + 40, f"I{rail}_RAW", f"I_{rail}", rot=90); C(f"C{n0 + 1}", "10n", x + 75, y + 50, f"I_{rail}")
        sh.place("Transistor_FET", "IRLML6402", f"Q{1 + 2 * i}", "IRLML6402", "Package_TO_SOT_SMD:SOT-23", x + 110, y, {2: sns, 3: sw, 1: gate}, rot=90)
        R(f"R{n0 + 2}", "10k", x + 95, y + 20, sns, gate); R(f"R{n0 + 3}", rg2, x + 115, y + 30, gate, drv)
        sh.place("Transistor_FET", "BSS138", f"Q{2 + 2 * i}", "BSS138", "Package_TO_SOT_SMD:SOT-23", x + 115, y + 55, {3: drv, 2: "GND", 1: f"EN_{rail}"})
        R(f"R{n0 + 4}", "100k", x + 100, y + 65, f"EN_{rail}", "GND")
        out = f"+{rail}_CARD"
        if rail == "6V5":
            sh.place("Device", "Polyfuse", "F1", ptc, "Fuse:Fuse_1812_4532Metric_Pad1.30x3.40mm_HandSolder", x + 140, y, {1: sw, 2: out}, rot=90)
        else:
            sh.place("Device", "Polyfuse", "F2", ptc, "Fuse:Fuse_1812_4532Metric_Pad1.30x3.40mm_HandSolder", x + 140, y, {1: sw, 2: "PTC_12V"}, rot=90)
            fb(sh, "FB1", x + 160, y, "PTC_12V", "FB_12V")
            sh.place("Device", "L", "L3", "10u SPI0705", "Inductor_SMD:L_7.3x7.3_H4.5", x + 180, y, {1: "FB_12V", 2: out}, rot=90)
            C("C85", "10u/50V", x + 195, y + 15, out, fp=C1210)
            sh.place("Device", "C_Polarized", "C86", "47u/63V", "Capacitor_THT:CP_Radial_D6.3mm_P2.50mm", x + 208, y + 15, {1: out, 2: "GND"})
        R(f"R{n0 + 5}", rled, x + 230, y + 15, out, f"LED_{rail}")
        sh.place("Device", "LED", f"D{7 + i}", "orange", "LED_SMD:LED_0805_2012Metric", x + 230, y + 33, {2: f"LED_{rail}", 1: "GND"}, rot=90)
        R(f"R{n0 + 6}", vtop, x + 250, y + 15, out, f"V_{rail}"); R(f"R{n0 + 7}", vbot, x + 250, y + 35, f"V_{rail}", "GND"); C(f"C{n0 + 2}", "100n", x + 262, y + 35, f"V_{rail}")
        TP(f"TP{7 + i}", out, x + 270, y - 10)
        pwr_flag(sh, 10 + i, out, x + 150, y - 15)
    # card-side 3V3 for the carrier-side pull-ups (on only while the card is powered)
    x, y = 470, 250
    sh.place("Regulator_Linear", "MCP1802x-xx02xOT", "U9", "MCP1802T-3302I/OT", SOT235, x, y, {1: "+6V5_CARD", 2: "GND", 3: "+6V5_CARD", 4: "U9_NC", 5: "+3V3_CARD"})
    C("C90", "1u", x - 20, y + 10, "+6V5_CARD"); C("C91", "1u", x + 20, y + 10, "+3V3_CARD")
    sh.note("U9: 3V3_CARD for the I2C and PGOOD pull-ups, only while card 6V5 is on (no back-feed into an unpowered card).", x - 30, y + 25)
    register(project, "power", sh, "A2", (f"{project} - power", "0.1", "generated by hw/tools/gen_projects.py"))

def mc_mcu(project):
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "mcu")], 3, f"{project}/mcu")
    R, C, TP = (lambda *a, **k: _mc_r(sh, *a, **k)), (lambda *a, **k: _mc_c(sh, *a, **k)), (lambda *a: _mc_tp(sh, *a))
    sh.note("STM32G473RCT6 (design input section 3; pin functions from ST open pin data via KiCad MCU_ST_STM32G4, check against DS12288 Table 12).\n"
            "IF1: OPAMP1 PGA-with-bias (VINP PA1, VINM0 PA3), out PA2; ADC1 differential IN3-IN4 = G x (IF1_P - IF1_N). IF2: OPAMP5 (VINP PB14, VINM0 PB15), out PA8;\n"
            "ADC5 differential IN1-IN2 (PA9 joined to PB15). AUX: ADC2 differential IN11-IN12 (PC5/PB2). Rails: ADC2 IN6/IN7/IN8, ADC3 IN5; COMP3/COMP5 trip.\n"
            "QUADSPI bank 1 master to the ESP32 (PB10 CLK, PB11 NCS, PB1/PB0/PA7/PA6 IO0-3), DATA_READY PB9. USART3 PC10/PC11 to the ESP32 (bootloader on USART3 per AN2606 Rev 71 Table 118).", 15, 15)
    pins = {1: "+3V3", 2: "STM_SPI_CS1_N", 3: "EN_6V5", 4: "EN_12V", 5: "HSE_IN", 6: "HSE_OUT", 7: "STM_NRST", 8: "V_6V5", 9: "I_6V5", 10: "V_12V",
            11: "XO_EN", 12: "STM_PGOOD", 13: "FE_IF1_P", 14: "PGA1_OUT", 15: "GND", 16: "+3V3", 17: "FE_IF1_N", 18: "TRIM_6V5", 19: "STM_SPI_CS0_N",
            20: "QSPI_IO3", 21: "QSPI_IO2", 22: "STM_PRSNT_N", 23: "FE_AUX_P", 24: "QSPI_IO1", 25: "QSPI_IO0", 26: "FE_AUX_N", 27: "GND", 28: "VREF",
            29: "+3V3_A", 30: "QSPI_CLK", 31: "GND", 32: "+3V3", 33: "QSPI_NCS", 34: "LED_STAT", 35: "I_12V", 36: "FE_IF2_P", 37: "FE_IF2_N",
            38: "STM_GPIO0", 39: "STM_GPIO2", 40: "STM_I2C_SCL", 41: "STM_I2C_SDA", 42: "PGA2_OUT", 43: "FE_IF2_N", 44: "EFUSE_FLT", 45: "PA11_NC",
            46: "STM_GPIO3", 47: "GND", 48: "+3V3", 49: "SWDIO", 50: "SWCLK", 51: "PA15_NC", 52: "UART_S2E", 53: "UART_E2S", 54: "STM_GPIO4",
            55: "STM_GPIO5", 56: "STM_SPI_SCLK", 57: "STM_SPI_MISO", 58: "STM_SPI_MOSI", 59: "STM_GPIO1", 60: "PB7_NC", 61: "STM_BOOT0", 62: "QSPI_DRDY",
            63: "GND", 64: "+3V3"}
    sh.place("MCU_ST_STM32G4", "STM32G473RCTx", "U10", "STM32G473RCT6", "Package_QFP:LQFP-64_10x10mm_P0.5mm", 200, 150, pins)
    for k in range(4): C(f"C{100 + k}", "100n", 60 + 12 * k, 60, "+3V3")
    C("C104", "4u7/25V", 108, 60, "+3V3", fp=C1206); C("C105", "1u", 125, 60, "+3V3_A"); C("C106", "100n", 137, 60, "+3V3_A")
    C("C107", "1u", 60, 90, "VREF"); C("C108", "100n", 72, 90, "VREF"); C("C109", "100n", 84, 90, "STM_NRST")
    R("R100", "10k", 96, 90, "STM_BOOT0", "GND")
    sh.place("Device", "Crystal", "Y1", "8MHz HC-49 SMD", "Crystal:Crystal_SMD_HC49-SD_HandSoldering", 80, 125, {1: "HSE_IN", 2: "HSE_OUT"})
    C("C110", "27p C0G", 70, 140, "HSE_IN"); C("C111", "27p C0G", 90, 140, "HSE_OUT")
    sh.place("Connector_Generic", "Conn_01x05", "J10", "SWD", "Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical", 60, 190,
             {1: "+3V3", 2: "SWDIO", 3: "SWCLK", 4: "STM_NRST", 5: "GND"})
    R("R101", "1k", 300, 70, "LED_STAT", "LED_STAT_A", rot=90)
    sh.place("Device", "LED", "D10", "green", "LED_SMD:LED_0805_2012Metric", 320, 80, {2: "LED_STAT_A", 1: "GND"}, rot=90)
    # V_BIAS = VREF/2
    R("R102", "10k", 300, 230, "VREF", "V_BIAS"); R("R103", "10k", 300, 250, "V_BIAS", "GND"); C("C112", "10u/16V", 312, 250, "V_BIAS", fp=C1206)
    TP("TP10", "V_BIAS", 320, 230); TP("TP11", "PGA1_OUT", 330, 120); TP("TP12", "PGA2_OUT", 340, 120)
    # front end per leg: card net -> 33n -> 10k to V_BIAS -> 100R -> 1n to V_BIAS -> STM32 pin
    legs = [("IF1_P", "FE_IF1_P"), ("IF1_N", "FE_IF1_N"), ("IF2_P", "FE_IF2_P"), ("IF2_N", "FE_IF2_N"), ("AUX_P", "FE_AUX_P"), ("AUX_N", "FE_AUX_N")]
    for k, (cn, pin) in enumerate(legs):
        y = 240 + 30 * k; ac = f"{cn}_AC"; n = 120 + 4 * k
        C(f"C{n}", "33n", 40, y, cn, ac, rot=90)
        R(f"R{n}", "10k", 75, y + 12, ac, "V_BIAS")
        R(f"R{n + 1}", "100R", 105, y, ac, pin, rot=90)
        C(f"C{n + 1}", "1n", 140, y + 12, pin, fp="Capacitor_SMD:C_0603_1608Metric")          # to GND (V_BIAS is AC ground through its 10 uF anyway)
    sh.note("Front end (each leg): the card's IF legs sit at ~5 V DC; 33 nF + 10k to V_BIAS (~0.5 kHz), 100 R + 1 nF (~1.6 MHz anti-alias).", 25, 415)
    register(project, "mcu", sh, "A2", (f"{project} - STM32G473, analog front end", "0.1", "generated by hw/tools/gen_projects.py"))

def mc_card(project):
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "card")], 4, f"{project}/card")
    R, C = (lambda *a, **k: _mc_r(sh, *a, **k)), (lambda *a, **k: _mc_c(sh, *a, **k))
    sh.note("CARD (RMI socket, MEZZ_INTERFACE.md section 2). Each digital card net reaches the STM32 and the ESP32 through its own 220 R (contention <= 7.5 mA);\n"
            "firmware gives each pin one owner, both MCUs high-Z after reset. Pull-ups: I2C 4.7k and PGOOD 10k to 3V3_CARD (only with card 6V5 on), PRSNT_N 100k to +3V3.\n"
            "REF: IO14M100.0 (Red Frequency IO 14 datasheet: 1 E/D, 2 GND, 3 OUT, 4 VDD; up to 30 mA) -> 100 nF -> 100 R -> REF_P; REF_N -> 100 R -> 100 nF -> GND (~1.1 Vpp diff on the card's 100 R).\n"
            "XO supply +3V3_XO through FB2 + 10 uF from +3V3_A; XO_EN 10k pull-down (REF off until PC3 drives it high; E/D polarity not in the datasheet, high = on assumed).\n"
            "ESP_PRSNT_N 220 R DNP: PRSNT_N would hold the ESP32 GPIO46 strap high without a card and block download mode (ESP32-S3 datasheet Table 3-3).", 15, 15)
    # socket block: placement and wiring copied from the carrier slot sheet (J2 at the owner's coordinates, rails, GND columns, label columns,
    # pull-up row R120-R123; owner's request 2026-12-10). The carrier's 33 R series resistors are not used here: each card signal goes
    # straight to a CARD_* label, and the STM32/ESP32 220 R pairs form the resistor array on the right.
    W = lambda *pts: [sh.wire(p0[0], p0[1], p1[0], p1[1], "") for p0, p1 in zip(pts, pts[1:])]
    P = lambda *a, **k: sh.place(*a, label_pins=False, snap=False, **k)
    JX, JY = 113.03, 121.92
    P("Connector_Generic", "Conn_02x20_Odd_Even", "J20", "PN2X20 (8.5 mm)", SOC, JX, JY, {p_: "" for p_ in RMI}, text_off=((-1.3, -29.21), (-9.0, -26.67)))
    XL, XR = JX - 5.08, JX + 7.62                               # odd pins on the left, even pins on the right
    row = lambda p_: JY - 22.86 + 2.54 * ((p_ - 1) // 2)
    HIER = {"IF1_P": "output", "IF1_N": "output", "IF2_P": "output", "IF2_N": "output", "AUX_P": "output", "AUX_N": "output"}
    gl, gr = [], []
    for p_, s_ in RMI.items():
        x0, y0, left = (XL, row(p_), True) if p_ % 2 else (XR, row(p_), False)
        if s_ == "GND": (gl if left else gr).append(y0); continue
        if s_ in ("6V5", "12V"): continue
        xe = 76.2 if left else 152.4
        W((x0, y0), (xe, y0))
        net = f"CARD_{s_}" if s_ in MC_CARD_DIG else s_
        if net in HIER: sh.hier_label(net, xe, y0, 180 if left else 0, HIER[net])
        else: sh.local_label(net, xe, y0, 180 if left else 0)
    # GND columns (as the carrier: x = pin -/+ 2.54, down to the GND symbols)
    for xp, xc, ys in ((XL, XL - 2.54, gl), (XR, XR + 2.54, gr)):
        for y0 in ys:
            W((xp, y0), (xc, y0))
            if y0 != min(ys): sh.junction(xc, y0)
        W((xc, min(ys)), (xc, row(39) + 5.08)); sh.gnd(xc, row(39) + 5.08)
    # rails: 6V5 on pins 1, 2, 3 (carrier layout), 12V on pin 4
    W((XL, row(1)), (XL - 2.54, row(1))); W((XL, row(3)), (XL - 2.54, row(3)), (XL - 2.54, row(1)), (XL - 2.54, 76.2), (XR + 2.54, 76.2), (XR + 2.54, row(2)), (XR, row(2)))
    sh.junction(XL - 2.54, row(1)); sh.power("+6V5_CARD", XL - 2.54, 76.2, 180)
    W((XR, row(4)), (XR + 8.89, row(4)), (XR + 8.89, 71.12)); sh.power("+12V_CARD", XR + 8.89, 71.12, 180)
    # pull-ups at the carrier's R120-R123 positions: I2C and PGOOD to 3V3_CARD (on only with the card powered), PRSNT_N 100k to +3V3
    for ref, val, x_, s_ in (("R240", "4.7k", 165.1, "I2C_SCL"), ("R241", "4.7k", 177.8, "I2C_SDA"), ("R242", "10k", 190.5, "PGOOD"), ("R243", "100k", 203.2, "PRSNT_N")):
        P("Device", "R", ref, val, R0805, x_, 82.55, {1: "", 2: ""}, text_off=((2.54, -1.27), (2.54, 1.27)))
        W((x_, 86.36), (x_, 88.9)); sh.local_label(f"CARD_{s_}", x_, 88.9, 90)     # text downwards (KiCad vertical label angles are inverted)
    W((165.1, 78.74), (165.1, 76.2), (177.8, 76.2), (184.15, 76.2), (190.5, 76.2), (190.5, 78.74)); W((177.8, 76.2), (177.8, 78.74))
    W((184.15, 72.39), (184.15, 76.2)); sh.junction(177.8, 76.2); sh.junction(184.15, 76.2); sh.power("+3V3_CARD", 184.15, 72.39, 180)
    W((203.2, 78.74), (203.2, 76.2)); sh.power("+3V3", 203.2, 76.2, 180)
    # resistor array: CARD_x -> 220 R -> STM_x (upper) and CARD_x -> 220 R -> ESP_x (lower); hierarchical labels typed as on the carrier slot sheet
    DIR = {"SPI_CS0_N": "input", "SPI_CS1_N": "input", "SPI_MISO": "output", "SPI_MOSI": "input", "SPI_SCLK": "input", "PGOOD": "output", "PRSNT_N": "output"}
    for k, s_ in enumerate(MC_CARD_DIG):
        y0 = 50.8 + 10.16 * k
        shape = DIR.get(s_, "bidirectional")
        P("Device", "R", f"R{200 + 2 * k}", "220R", R0805, 241.3, y0, {1: "", 2: ""}, rot=90, text_off=((-5.6, -1.7), (0.8, -1.7)))
        P("Device", "R", f"R{201 + 2 * k}", "220R", R0805, 241.3, y0 + 5.08, {1: "", 2: ""}, rot=90, text_off=((-5.6, -1.7), (0.8, -1.7)),
          dnp=(s_ == "PRSNT_N"))                                 # PRSNT_N DNP on the ESP side: GPIO46 strap (owner 2026-12-10)
        sh.local_label(f"CARD_{s_}", 228.6, y0, 180); W((228.6, y0), (233.68, y0), (237.49, y0)); sh.junction(233.68, y0)
        W((233.68, y0), (233.68, y0 + 5.08), (237.49, y0 + 5.08))
        W((245.11, y0), (254.0, y0)); sh.hier_label(f"STM_{s_}", 254.0, y0, 0, shape)
        W((245.11, y0 + 5.08), (254.0, y0 + 5.08)); sh.hier_label(f"ESP_{s_}", 254.0, y0 + 5.08, 0, shape)
    # reference (generated placement, below the socket block)
    x, y = 120, 205
    sh.place("Oscillator", "ASE-xxxMHz", "X1", "IO14M100.0", "Oscillator:Oscillator_SMD_EuroQuartz_XO53-4Pin_5.0x3.2mm_HandSoldering", x, y,
             {1: "XO_EN", 2: "GND", 3: "XO_OUT", 4: "+3V3_XO"})
    sh.place("Device", "FerriteBead", "FB2", "BLM21PG300SN1D", FB, x - 50, y - 30, {1: "+3V3_A", 2: "+3V3_XO"}, rot=90)   # XO supply filter (owner 2026-12-10)
    C("C253", "10u/16V", x - 35, y - 15, "+3V3_XO", fp=C1206); C("C250", "100n", x - 20, y - 15, "+3V3_XO")
    pwr_flag(sh, 13, "+3V3_XO", x - 35, y - 40)                                      # the bead is passive: the branch needs its own flag
    R("R254", "10k", x - 20, y + 20, "XO_EN", "GND")                                  # REF off until firmware drives PC3 high (owner 2026-12-10)
    R("R250", "0R", x + 25, y, "XO_OUT", "REF_SRC", rot=90, fp="Resistor_SMD:R_0603_1608Metric")   # owned 0603 0R (Comet has no 0805 0R)
    C("C251", "100n", x + 45, y, "REF_SRC", "REF_PX", rot=90); R("R251", "100R", x + 65, y, "REF_PX", "REF_P", rot=90)
    R("R252", "100R", x + 65, y + 20, "REF_N", "REF_NX", rot=90); C("C252", "100n", x + 85, y + 30, "REF_NX")
    sh.place("Connector", "Conn_Coaxial", "J21", "U.FL ext REF (DNP)", "Connector_Coaxial:U.FL_Hirose_U.FL-R-SMT-1_Vertical", x + 10, y + 45, {1: "REF_EXT", 2: "GND"}, dnp=True)
    R("R253", "0R", x + 30, y + 45, "REF_EXT", "REF_SRC", rot=90, dnp=True)
    for k in range(4):
        sh.place("Mechanical", "MountingHole_Pad", f"H{1 + k}", "M3 card standoff", "MountingHole:MountingHole_3.2mm_M3_Pad", 40 + 15 * k, 270, {1: "GND"})
    register(project, "card", sh, "A3", (f"{project} - card socket, shared signals, reference", "0.1", "generated by hw/tools/gen_projects.py"))

def mc_esp(project):
    root = ROOT_UUID(project)
    sh = Sheet(project, root, [uid("sheet", "esp")], 5, f"{project}/esp")
    sh.note("ESP32-S3-DevKitC-1 (N16R8) in two 1x22 sockets (stitched 1x20 + 1x2). Header pin lists: DevKitC-1 v1.1 schematic (J1/J3), checked 2026-12-10.\n"
            "Rows 22.86 mm (900 mil) apart, pin centres 1.27 mm inside the 25.40 mm board (Espressif DXF_ESP32-S3-DevKitC-1_V1.1_20220429). Not used: GPIO35-37 (octal PSRAM), 43/44 (UART0), 19/20 (USB), 38 (RGB LED), 45, 0.\n"
            "QUADSPI slave on SPI2 IO_MUX pins (CLK 12, CS 10, IO0 11, IO1 13, IO2 14, IO3 9). The DevKit's 3V3 pins are outputs of its own LDO: not connected.", 15, 15)
    gp = {12: "QSPI_CLK", 10: "QSPI_NCS", 11: "QSPI_IO0", 13: "QSPI_IO1", 14: "QSPI_IO2", 9: "QSPI_IO3", 8: "QSPI_DRDY", 17: "UART_E2S", 18: "UART_S2E",
          15: "STM_BOOT0", 16: "STM_NRST", 1: "ESP_SPI_SCLK", 2: "ESP_SPI_MOSI", 4: "ESP_SPI_MISO", 5: "ESP_SPI_CS0_N", 6: "ESP_SPI_CS1_N",
          7: "ESP_I2C_SCL", 21: "ESP_I2C_SDA", 39: "ESP_GPIO0", 40: "ESP_GPIO1", 41: "ESP_GPIO2", 42: "ESP_GPIO3", 47: "ESP_GPIO4", 48: "ESP_GPIO5",
          3: "ESP_PGOOD", 46: "ESP_PRSNT_N"}           # ESP_PRSNT_N reaches the card only through a DNP 220 R (card sheet)
    g = lambda n: gp.get(n, f"ESP_IO{n}_NC")
    j1 = {1: "DK_3V3_NC", 2: "DK_3V3B_NC", 3: "DK_RST_NC", 4: g(4), 5: g(5), 6: g(6), 7: g(7), 8: g(15), 9: g(16), 10: g(17), 11: g(18), 12: g(8),
          13: g(3), 14: g(46), 15: g(9), 16: g(10), 17: g(11), 18: g(12), 19: g(13), 20: g(14), 21: "+5V0_DK", 22: "GND"}
    j3 = {1: "GND", 2: g(43), 3: g(44), 4: g(1), 5: g(2), 6: g(42), 7: g(41), 8: g(40), 9: g(39), 10: g(38), 11: g(37), 12: g(36), 13: g(35),
          14: g(0), 15: g(45), 16: g(48), 17: g(47), 18: g(21), 19: g(20), 20: g(19), 21: "GND", 22: "GND"}
    sh.place("Connector_Generic", "Conn_01x22", "J30", "DevKit J1 (1x20 + 1x2)", "Connector_PinSocket_2.54mm:PinSocket_1x22_P2.54mm_Vertical", 90, 130, j1)
    sh.place("Connector_Generic", "Conn_01x22", "J31", "DevKit J3 (1x20 + 1x2)", "Connector_PinSocket_2.54mm:PinSocket_1x22_P2.54mm_Vertical", 220, 130, j3)
    register(project, "esp", sh, "A3", (f"{project} - ESP32-S3-DevKitC-1", "0.1", "generated by hw/tools/gen_projects.py"))

mk(MC)
mc_power(MC)
mc_mcu(MC)
mc_card(MC)
mc_esp(MC)
root_sheet(MC, [("power", "12 V in, eFuse, two TPS54231 bucks, 6V5 LDO with trim, 3V3/3V3_A, card rail switches and sensing (generated)"),
                ("mcu", "STM32G473RCT6, PGA/ADC front end, crystal, SWD (generated)"),
                ("card", "RMI socket, shared card signals (220 R to each MCU), pull-ups, 100 MHz reference (generated)"),
                ("esp", "ESP32-S3-DevKitC-1 sockets (generated)")], "radar_minicarrier: single-card bench tester (design/MINI_CARRIER_DESIGN_INPUT.md rev 0.1)")

finalize_all()
print("done")
