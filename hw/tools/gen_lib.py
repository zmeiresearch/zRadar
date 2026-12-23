"""Generate lib/radar.kicad_sym and lib/radar.pretty/*.kicad_mod from the datasheets in /datasheets.

Pin tables come from the manufacturer datasheets (see the `src` field of each part). Footprints: Mini-Circuits
parts are transcribed from the case-style PDFs; every transcribed footprint is marked UNVERIFIED in its description
and must be checked against the datasheet before the PCB is ordered.
"""
import os, re, uuid, math
HW = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NS = uuid.UUID("0b0e6f0a-77c1-4f0b-9d51-3c1b6a5e2a77")
uid = lambda *p: str(uuid.uuid5(NS, "/".join(map(str, p))))
DS = "${KIPRJMOD}/../../private/datasheets/"

# ------------------------------------------------------------------ symbols
# pins: (number, name, electrical type, side)  side in L R T B; listed in drawing order (L/R top->bottom, T/B left->right)
# stacked: pins with the same name on the same side are drawn as one pin (extra pins hidden, passive, same position)
PARTS = [
 dict(name="LMX2491", ref="U", value="LMX2491RTWR", fp="Package_DFN_QFN:WQFN-24-1EP_4x4mm_P0.5mm_EP2.6x2.6mm", ds="lmx2491.pdf",
      mfr="Texas Instruments", mpn="LMX2491RTWR", desc="6.4 GHz low-noise fractional-N PLL with ramp/chirp generator, VQFN-24 (RTW)",
      pins=[(9,"OSCin","input","L"),(10,"GND/OSCin*","passive","L"),(4,"Fin","input","L"),(5,"Fin*","input","L"),
            (13,"CE","input","L"),(14,"CLK","input","L"),(15,"DATA","input","L"),(16,"LE","input","L"),
            (24,"CPout","output","R"),(17,"MUXout","bidirectional","R"),(12,"MOD","bidirectional","R"),
            (20,"TRIG1","bidirectional","R"),(21,"TRIG2","bidirectional","R"),(23,"Rset (NC)","no_connect","R"),
            (22,"Vcp","power_in","T"),(6,"Vcc","power_in","T"),(7,"Vcc","power_in","T"),(8,"Vcc","power_in","T"),(18,"Vcc","power_in","T"),(19,"Vcc","power_in","T"),
            (1,"GND","power_in","B"),(2,"GND","power_in","B"),(3,"GND","power_in","B"),(11,"GND","power_in","B"),(25,"GND","power_in","B")]),
 dict(name="PMA3-83LN+", ref="U", value="PMA3-83LN+", fp="radar:MCL_DQ1225_QFN-12-1EP_3x3mm", ds="PMA3-83LN+.pdf",
      mfr="Mini-Circuits", mpn="PMA3-83LN+", desc="Low-noise wideband MMIC amplifier 0.5-8 GHz, case DQ1225. Pad 8 = RF-OUT and DC in; pads 1,3-7,9,10 not used internally (grounded on the test board), 11,12 NC",
      pins=[(2,"RF-IN","passive","L"),(8,"RF-OUT / DC-IN","passive","R"),
            (11,"NC (11)","no_connect","T"),(12,"NC (12)","no_connect","T"),
            (1,"NC/GND","passive","B"),(3,"NC/GND","passive","B"),(4,"NC/GND","passive","B"),(5,"NC/GND","passive","B"),(6,"NC/GND","passive","B"),
            (7,"NC/GND","passive","B"),(9,"NC/GND","passive","B"),(10,"NC/GND","passive","B"),(13,"GND","power_in","B")]),
 dict(name="JSW2-63DR+", ref="U", value="JSW2-63DR+", fp="radar:MCL_MT1818_QFN-12-1EP_2x2mm", ds="JSW2-63DR+.pdf",
      mfr="Mini-Circuits", mpn="JSW2-63DR+", desc="SPDT reflective RF switch 5-6000 MHz with internal driver, VDD 2.3-4.8 V, case MT1818. Control pad 7 + Enable pad 8 (low = shutdown). Ports must be at 0 V DC",
      pins=[(2,"RFCOM","passive","L"),(11,"RF1","passive","R"),(5,"RF2","passive","R"),
            (9,"VDD","power_in","T"),(7,"Control","input","T"),(8,"Enable","input","T"),
            (1,"GND","power_in","B"),(3,"GND","power_in","B"),(4,"GND","power_in","B"),(6,"GND","power_in","B"),(10,"GND","power_in","B"),(12,"GND","power_in","B"),(13,"GND","power_in","B")]),
 dict(name="HSWA2-63DR+", ref="U", value="HSWA2-63DR+", fp="radar:MCL_DG983-3_QFN-20-1EP_4x4mm", ds="HSWA2-63DR+_dashboard.pdf",
      mfr="Mini-Circuits", mpn="HSWA2-63DR+", desc="SP2T absorptive RF switch 0.1-6 GHz, VDD 2.7-5.5 V, case DG983-3. Control1 (17) high + Control2 (16) low = COM-RF1; pads 5 and 6 are GND in the pad diagram but missing from the pad table; low/high = COM-RF2; both low = all off; both high unsupported. Ports must be at 0 V DC",
      pins=[(8,"RF COM","passive","L"),(3,"RF1","passive","R"),(13,"RF2","passive","R"),
            (20,"VDD","power_in","T"),(17,"Control 1","input","T"),(16,"Control 2","input","T"),
            (1,"GND","power_in","B"),(2,"GND","power_in","B"),(4,"GND","power_in","B"),(5,"GND","power_in","B"),(6,"GND","power_in","B"),(7,"GND","power_in","B"),(9,"GND","power_in","B"),(10,"GND","power_in","B"),
            (11,"GND","power_in","B"),(12,"GND","power_in","B"),(14,"GND","power_in","B"),(15,"GND","power_in","B"),(18,"GND","power_in","B"),(19,"GND","power_in","B"),(21,"GND","power_in","B")]),
 dict(name="LFCN-6000+", ref="FL", value="LFCN-6000+", fp="radar:MCL_FV1206_LFCN", ds="LFCN-6000+.pdf",
      mfr="Mini-Circuits", mpn="LFCN-6000+", desc="Ceramic low-pass filter DC-6000 MHz, 3.2 x 1.6 mm. Not a DC block",
      pins=[(1,"RF IN","passive","L"),(3,"RF OUT","passive","R"),(2,"GND","power_in","B"),(4,"GND","power_in","B")]),
 dict(name="BFCN-5750+", ref="FL", value="BFCN-5750+", fp="radar:MCL_FV1206-4", ds="BFCN-5750+.pdf",
      mfr="Mini-Circuits", mpn="BFCN-5750+", desc="Ceramic band-pass filter 5650-5850 MHz, case FV1206-4. Not a DC block",
      pins=[(1,"IN","passive","L"),(3,"OUT","passive","R"),(2,"GND","power_in","B"),(4,"GND","power_in","B")]),
 dict(name="MAC-60LH+", ref="U", value="MAC-60LH+", fp="radar:MCL_DZ1650", ds="MAC-60LH+.pdf",
      mfr="Mini-Circuits", mpn="MAC-60LH+", desc="Hermetic LTCC passive double-balanced mixer, level 10 (LO +10 dBm), LO/RF 1600-6000 MHz, IF DC-2000 MHz, case DZ1650. Replaces MCA1-60LH+",
      pins=[(10,"LO","passive","L"),(5,"RF","passive","L"),(3,"IF","passive","R"),
            (1,"GND","power_in","B"),(2,"GND","power_in","B"),(4,"GND","power_in","B"),(6,"GND","power_in","B"),(7,"GND","power_in","B"),(8,"GND","power_in","B"),(9,"GND","power_in","B")]),
 dict(name="MCA1-60LH+", ref="U", value="MCA1-60LH+", fp="radar:MCL_DZ885", ds="MCA1-60LH+.pdf",
      mfr="Mini-Circuits", mpn="MCA1-60LH+", desc="LTCC passive double-balanced mixer, level 10 (LO +10 dBm), LO/RF 1700-6000 MHz, IF DC-2000 MHz, case DZ885. MAC-60LH+ (DZ1650) is the datasheet-recommended replacement",
      pins=[(10,"LO","passive","L"),(5,"RF","passive","L"),(3,"IF","passive","R"),
            (1,"GND","power_in","B"),(2,"GND","power_in","B"),(4,"GND","power_in","B"),(6,"GND","power_in","B"),(7,"GND","power_in","B"),(8,"GND","power_in","B"),(9,"GND","power_in","B")]),
 dict(name="MCA1-80LH+", ref="U", value="MCA1-80LH+", fp="radar:MCL_DZ885", ds="MCA1-80LH+.pdf",
      mfr="Mini-Circuits", mpn="MCA1-80LH+", desc="LTCC passive double-balanced mixer, level 10 (LO +10 dBm), LO/RF 2800-8000 MHz, case DZ885 (PL-045), pin-compatible with MCA1-60LH+. MAC-80LH+ (DZ1650) is the datasheet-recommended replacement",
      pins=[(10,"LO","passive","L"),(5,"RF","passive","L"),(3,"IF","passive","R"),
            (1,"GND","power_in","B"),(2,"GND","power_in","B"),(4,"GND","power_in","B"),(6,"GND","power_in","B"),(7,"GND","power_in","B"),(8,"GND","power_in","B"),(9,"GND","power_in","B")]),
 dict(name="TPS7A94", ref="U", value="TPS7A9401DSCR", fp="Package_SON:Texas_DSC0010J", ds="tps7a94.pdf",
      mfr="Texas Instruments", mpn="TPS7A9401DSCR", desc="1 A ultra-low-noise LDO, VIN 1.7-5.7 V (abs. max 6.0 V), output set by a resistor on NR/SS, WSON-10 (DSC)",
      pins=[(1,"IN","power_in","L"),(2,"IN","power_in","L"),(3,"EN_UV","input","L"),
            (9,"OUT","power_out","R"),(10,"OUT","power_out","R"),(8,"SNS","input","R"),(7,"NR/SS","passive","R"),(5,"FB_PG","input","R"),(4,"PG","open_collector","R"),
            (6,"GND","power_in","B"),(11,"GND","power_in","B")]),
 dict(name="TPS22918", ref="U", value="TPS22918DBVR", fp="Package_TO_SOT_SMD:SOT-23-6", ds="tps22918.pdf",
      mfr="Texas Instruments", mpn="TPS22918DBVR", desc="5.5 V, 2 A load switch with controlled rise time, SOT-23-6. ON active high, do not float",
      pins=[(1,"VIN","power_in","L"),(3,"ON","input","L"),(4,"CT","passive","L"),(6,"VOUT","power_out","R"),(5,"QOD","passive","R"),(2,"GND","power_in","B")]),
 dict(name="OPA210", ref="U", value="OPA210AID", fp="Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", ds="opa210.pdf",
      mfr="Texas Instruments", mpn="OPA210AID", desc="2.2 nV/rtHz precision op amp, SOIC-8 (D). Pins 1, 5, 8 NC",
      pins=[(3,"+IN","input","L"),(2,"-IN","input","L"),(6,"OUT","output","R"),(7,"V+","power_in","T"),(4,"V-","power_in","B"),
            (1,"NC (1)","no_connect","R"),(5,"NC (5)","no_connect","R"),(8,"NC (8)","no_connect","R")]),     # unstacked 2026-11-05 (datasheet Table 5-1); first placed on the LO pll sheet. The owner relinks U23 to the stock op-amp triangle Amplifier_Operational:OPA1641 (same pinout, NC 1/5/8 hidden): the only allowed hidden-pin exception (owner, 2026-11-07)
 dict(name="OPA1611", ref="U", value="OPA1611AID", fp="Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", ds="opa1611.pdf",
      mfr="Texas Instruments", mpn="OPA1611AID", desc="1.1 nV/rtHz SoundPlus audio op amp, SOIC-8 (D). Pins 1, 5, 8 NC",
      pins=[(3,"+IN","input","L"),(2,"-IN","input","L"),(6,"OUT","output","R"),(7,"V+","power_in","T"),(4,"V-","power_in","B"),
            (1,"NC","no_connect","R"),(5,"NC","no_connect","R"),(8,"NC","no_connect","R")]),
 dict(name="LM53603", ref="U", value="LM53603AMPWPT", fp="radar:TI_PWP0016D_HTSSOP-16-1EP", ds="lm53602.pdf",
      mfr="Texas Instruments", mpn="LM53603AMPWPT", desc="3 A, 3.5-36 V synchronous 2.1 MHz buck, adjustable 3.3-10 V (FB = 1 V), SYNC 1.9-2.3 MHz, FPWM, RESET, HTSSOP-16 (PWP). Datasheet shared with LM53602",
      pins=[(12,"VIN","power_in","L"),(13,"VIN","power_in","L"),(11,"EN","input","L"),(6,"SYNC","input","L"),(7,"FPWM","input","L"),
            (1,"SW","power_out","R"),(2,"SW","power_out","R"),(3,"CBOOT","passive","R"),(4,"VCC","power_out","R"),(5,"BIAS","power_in","R"),(9,"FB","input","R"),(8,"RESET","open_collector","R"),
            (10,"AGND","power_in","B"),(15,"PGND","power_in","B"),(16,"PGND","power_in","B"),(17,"EP","power_in","B"),(14,"NC","no_connect","B")]),
 dict(name="TPS259470A", ref="U", value="TPS259470ARPWR", fp="radar:TI_RPW0010A_VQFN-HR-10", ds="tps25947.pdf",
      mfr="Texas Instruments", mpn="TPS259470ARPWR", desc="2.7-23 V, 5.5 A eFuse, true reverse-current blocking, reverse-polarity protection to -15 V, adjustable OVLO/UVLO, active current limit (ILM 0.5-6 A), auto-retry, QFN-10 2x2 mm (RPW). Pads 11-14 are the L-shaped corner legs of pads 1, 4, 7, 10 (the Mouser/SamacSys symbol mislabels them). TPS259474x = circuit breaker with PG/PGTH on pins 3/4",
      pins=[(1,"EN/UVLO","input","L"),(11,"EN/UVLO","input","L"),(2,"OVLO","input","L"),(3,"AUXOFF","open_collector","L"),(4,"FLT","open_collector","L"),(12,"FLT","open_collector","L"),
            (5,"IN","power_in","T"),(6,"OUT","power_out","R"),(7,"DVDT","passive","R"),(13,"DVDT","passive","R"),(9,"ILM","passive","R"),(10,"ITIMER","passive","R"),(14,"ITIMER","passive","R"),(8,"GND","power_in","B")]),
 dict(name="TPS25921A", ref="U", value="TPS25921ADR", fp="Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", ds="tps25921a.pdf",
      mfr="Texas Instruments", mpn="TPS25921ADR", desc="4.5-18 V (20 V abs. max), 1.6 A eFuse, SOIC-8 (D), auto-retry: adjustable OVP and UVLO on ENUV/OVP (1.39 V thresholds, three-resistor ladder), current limit 0.4-1.6 A from RILIM (I = 10.73 mA/kOhm * R - 0.018 A), SS sets the output slew rate (I(SS) 1 uA, gain 4.85), FLT open drain. No reverse-polarity protection.",
      pins=[(4,"IN","power_in","L"),(3,"ENUV","input","L"),(8,"OVP","input","L"),
            (5,"OUT","power_out","R"),(6,"FLT","open_collector","R"),(7,"ILIM","passive","R"),(2,"SS","passive","R"),
            (1,"GND","power_in","B")]),
 dict(name="SN74AXC4T774", ref="U", value="SN74AXC4T774PWR", fp="Package_SO:TSSOP-16_4.4x5mm_P0.65mm", ds="sn74axc4t774.pdf",
      mfr="Texas Instruments", mpn="SN74AXC4T774PWR", desc="4-bit dual-supply translator, VCCA/VCCB 0.65-3.6 V, per-bit direction (DIR high = A to B), OE high = isolation; DIR and OE referenced to VCCA; TSSOP-16 (PW)",
      pins=[(3,"A1","bidirectional","L"),(4,"A2","bidirectional","L"),(5,"A3","bidirectional","L"),(6,"A4","bidirectional","L"),
            (1,"DIR1","input","L"),(2,"DIR2","input","L"),(7,"DIR3","input","L"),(8,"DIR4","input","L"),(9,"OE","input","L"),
            (14,"B1","bidirectional","R"),(13,"B2","bidirectional","R"),(12,"B3","bidirectional","R"),(11,"B4","bidirectional","R"),
            (16,"VCCA","power_in","T"),(15,"VCCB","power_in","T"),(10,"GND","power_in","B")]),
 dict(name="SN74LV1T32", ref="U", value="SN74LV1T32DBVR", fp="Package_TO_SOT_SMD:SOT-23-5", ds="sn74lv1t32.pdf",
      mfr="Texas Instruments", mpn="SN74LV1T32DBVR", desc="Single 2-input positive-OR gate, VCC 1.6-5.5 V, single-supply translator inputs (VIH 1.37 V at VCC 3.0-3.3 V: 1.8 V logic in, VCC logic out), SOT-23-5 (DBV; SC70 DCK has the same pinout). With A and B tied together it is a buffer, pin-compatible with the SN74LV1T34 (pin 1 NC there)",
      pins=[(1,"A","input","L"),(2,"B","input","L"),(4,"Y","output","R"),(5,"VCC","power_in","T"),(3,"GND","power_in","B")]),
 dict(name="CCHD-950", ref="X", value="CCHD-950X-25-100.000", fp="radar:Crystek_CCHD-950_9x14mm", ds="CCHD-950.pdf",
      mfr="Crystek", mpn="CCHD-950X-25-100.000", desc="Ultra-low phase noise 3.3 V HCMOS oscillator 45-130 MHz, 9 x 14 mm, no enable pin; 100 MHz: -143/-157.5/-164.7/-168.6 dBc/Hz at 1k/10k/100k/1M. X option = -40..+85 C, +-25 ppm",
      pins=[(4,"Vdd","power_in","T"),(3,"OUT","output","R"),(1,"NC","no_connect","L"),(2,"GND","power_in","B")]),
 dict(name="AD9508", ref="U", value="AD9508BCPZ", fp="radar:ADI_AD9508BCPZ_LFCSP-24", ds="AD9508.pdf",
      mfr="Analog Devices", mpn="AD9508BCPZ", desc="4-output clock fanout buffer with dividers (1-1024 SPI/I2C, 1-16 pin-strapped), LVDS/HSTL/CMOS, VDD 2.5/3.3 V, LFCSP-24 (CP-24-14). Pin programming: S0-S3 = output dividers 0-3, S4/S5 = logic levels (PROG_SEL = 1)",
      pins=[(21,"CLK","input","L"),(22,"~{CLK}","input","L"),(23,"IN_SEL","input","L"),(20,"SYNC","input","L"),(18,"RESET","input","L"),(15,"PROG_SEL","input","L"),
            (19,"SCLK/SCL/S0","input","L"),(24,"SDIO/SDA/S1","bidirectional","L"),(1,"CS/S2","input","L"),(4,"SDO/S3","bidirectional","L"),(9,"S4","input","L"),(10,"S5","input","L"),
            (2,"OUT0","output","R"),(3,"~{OUT0}","output","R"),(7,"OUT1","output","R"),(8,"~{OUT1}","output","R"),(11,"OUT2","output","R"),(12,"~{OUT2}","output","R"),(16,"OUT3","output","R"),(17,"~{OUT3}","output","R"),
            (6,"VDD","power_in","T"),(13,"VDD","power_in","T"),(5,"EXT_CAP0","passive","T"),(14,"EXT_CAP1","passive","T"),
            (25,"VSS (EP)","power_in","B")]),
 dict(name="AFE5801", ref="U", value="AFE5801IRGCT", fp="Package_DFN_QFN:QFN-64-1EP_9x9mm_P0.5mm_EP7.35x7.35mm", ds="afe5801.pdf",
      mfr="Texas Instruments", mpn="AFE5801IRGCT", desc="8-channel VGA (-5..+31 dB, 0.125 dB steps) + 12-bit 5-65 MSPS ADC, serial LVDS, 3.3 V/1.8 V, QFN-64 (RGC); thermal pad 7.4 mm (stock footprint EP 7.35 mm: check). Pins 26, 27, 60 do not connect",
      pins=[(1,"IN1P","passive","L"),(2,"IN1M","passive","L"),(3,"IN2P","passive","L"),(4,"IN2M","passive","L"),(5,"IN3P","passive","L"),(6,"IN3M","passive","L"),
            (7,"IN4P","passive","L"),(8,"IN4M","passive","L"),(9,"IN5P","passive","L"),(10,"IN5M","passive","L"),(11,"IN6P","passive","L"),(12,"IN6M","passive","L"),
            (13,"IN7P","passive","L"),(14,"IN7M","passive","L"),(15,"IN8P","passive","L"),(16,"IN8M","passive","L"),
            (21,"CLKINP","input","L"),(22,"CLKINM","input","L"),(17,"VCM","passive","L"),(64,"VCM","passive","L"),(25,"VREF_IN","passive","L"),
            (50,"D1P","output","R"),(49,"D1M","output","R"),(48,"D2P","output","R"),(47,"D2M","output","R"),(46,"D3P","output","R"),(45,"D3M","output","R"),
            (44,"D4P","output","R"),(43,"D4M","output","R"),(38,"D5P","output","R"),(37,"D5M","output","R"),(36,"D6P","output","R"),(35,"D6M","output","R"),
            (34,"D7P","output","R"),(33,"D7M","output","R"),(32,"D8P","output","R"),(31,"D8M","output","R"),
            (42,"DCLKP","output","R"),(41,"DCLKM","output","R"),(40,"FCLKP","output","R"),(39,"FCLKM","output","R"),(None,None,None,"R"),(None,None,None,"R"),
            (56,"SCLK","input","R"),(55,"SDATA","input","R"),(54,"SEN","input","R"),(53,"SDOUT","output","R"),(57,"RESET","input","R"),(59,"PDN","input","R"),(58,"SYNC","input","R"),
            (18,"AVDD3","power_in","T"),(19,"AVDD18","power_in","T"),(24,"AVDD18","power_in","T"),(62,"AVDD18","power_in","T"),
            (28,"FVDD","power_in","T"),(30,"DVDD18","power_in","T"),(51,"DVDD18","power_in","T"),
            (20,"AVSS","power_in","B"),(23,"AVSS","power_in","B"),(61,"AVSS","power_in","B"),(63,"AVSS","power_in","B"),(65,"AVSS","power_in","B"),
            (29,"DVSS","power_in","B"),(52,"DVSS","power_in","B"),(26,"NC (26)","no_connect","B"),(27,"NC (27)","no_connect","B"),(60,"NC (60)","no_connect","B")]),
 dict(name="MM8130-2600", ref="J", value="MM8130-2600RB8", fp="radar:Murata_MM8130-2600_SWF", ds="MM8130_Microwave_Coaxial_Conn_Cat030E.pdf",
      mfr="Murata", mpn="MM8130-2600RB8", desc="Microwave coaxial connector with switch (SWF type, normally through IN-OUT, a probe breaks it), DC-6 GHz, 50 ohm, 2.5 x 2.5 x 1.4 mm. Pads 1 = IN, 2 = OUT, 3-6 = ground (pad numbering from the SamacSys/Mouser model, checked against the catalogue land pattern). Mouser 81-MM8130-2600RB8",
      pins=[(1,"IN","passive","L"),(2,"OUT","passive","R"),(3,"GND","power_in","B"),(4,"GND","power_in","B"),(5,"GND","power_in","B"),(6,"GND","power_in","B")]),
]

def _i9_part():
    """200-pin SODIMM symbol laid out by function (not by pin number) so that bus members sit together: slot buses J1-J3 and
    miscellaneous signals on the left, AFE / Ethernet buses and the supply pins on the right, a two-slot gap between buses."""
    import sys; sys.path.insert(0, os.path.dirname(__file__))
    import i9data, busdefs
    from collections import defaultdict
    rows = i9data.load_map(); assign = i9data.load_assign()
    bus_pins, misc, unused, nc = defaultdict(list), [], [], []
    for n in range(1, 201):
        if n in i9data.GND or n in i9data.V5: continue
        nm = i9data.ETH.get(n) or assign.get(n)
        if nm:
            nm = busdefs.fpga_net(nm)
            b = busdefs.bus_of(nm)
            if b: bus_pins[b].append((busdefs.BUSES[b[1]]["members"].index(nm.split(".", 1)[1]), n))
            else: misc.append((nm, n))
        elif n in rows: unused.append(n)
        else: nc.append(n)
    def info(n):
        if n in i9data.GND: return (n, "GND", "passive")
        if n in i9data.V5: return (n, "5V", "passive")
        if n in i9data.ETH: return (n, i9data.ETH[n], "passive")
        if n in rows: return (n, f"{rows[n]['ball']} B{rows[n]['bank']}", "bidirectional")
        return (n, "NC", "no_connect")
    gap = lambda side, k=2: [(None, None, None, side)] * k
    def bus_group(b, side):
        return [(*info(n), side) for _, n in sorted(bus_pins[b])] + gap(side)
    left, right = [], []
    # J2 block first: the order of the hand-owned fpga sheet, which was drawn before the slots were renumbered (rev 0.4.22, J1 <-> J2)
    for b in (("J2", "RMI"), ("J1", "RMI"), ("J3", "RMI")): left += bus_group(b, "L")
    # spare clock pins first, by pin number: where the hand-owned fpga sheet has them (they sorted first as "(reserved)");
    # pin 151 (spare SPARE_CLK_N until rev 0.4.34, now the AD9508 RESET) keeps that slot so the sheet's wiring stays valid
    left += [(*info(n), "L") for _, n in sorted(misc, key=lambda m: ("" if m[0].startswith("SPARE_") or m[1] == 151 else m[0], m[1]))] + gap("L")
    left += [(*info(n), "L") for n in unused] + gap("L") + [(*info(n), "L") for n in nc]
    for b in (("AFE", "LVDS"), ("AFE", "CTL"), ("ETH1", "MDI"), ("ETH2", "MDI")): right += bus_group(b, "R")
    right += [(*info(n), "R") for n in i9data.GND] + gap("R") + [(*info(n), "R") for n in i9data.V5]
    pins = left + right + [("MP1", "MP", "passive", "L"), ("MP2", "MP", "passive", "R")]
    return dict(name="i9_SODIMM200", ref="J", value="Colorlight i9 (SODIMM-200)", fp="radar:TE_1473149-4_SODIMM200", ds="ecp5/colorlight/colorlight_i9_v7.x.md",
                mfr="Colorlight / TE (socket 1473149-4)", mpn="TE 1473149-4", pins=pins, stack=False,
                desc="Colorlight i9 v7.x module, 200-pin DDR2 SODIMM socket. Pin names = ECP5 ball and bank (design/I9_SODIMM_MAP.md); footprint = own TE 1473149-4 pattern from TE drawing C-1473149 (radar:TE_1473149-4_SODIMM200); MP1/MP2 hold-down pads go to GND")
PARTS.append(dict(name="TPS7A4700", ref="U", value="TPS7A4700RGWR", h=45.72, fp="Package_DFN_QFN:Texas_RGW0020A_VQFN-20-1EP_5x5mm_P0.65mm_EP3.15x3.15mm", ds="tps7a47.pdf",
      mfr="Texas Instruments", mpn="TPS7A4700RGWR", desc="36 V, 1 A, ultralow-noise LDO with ANY-OUT programming (1.4 V + the sum of the pins strapped to GND), VQFN-20 (RGW). Vendor library: SamacSys; footprint here = stock KiCad RGW0020A",
      pins=[(15,"IN","power_in","L"),(16,"IN","power_in","L"),(13,"EN","input","L"),(14,"NR","passive","L"),
            (1,"OUT","power_out","R"),(20,"OUT","power_out","R"),(3,"SENSE","input","R"),
            (12,"0P1V","passive","R"),(11,"0P2V","passive","R"),(10,"0P4V","passive","R"),(9,"0P8V","passive","R"),(8,"1P6V","passive","R"),(6,"3P2V","passive","R"),(5,"6P4V1","passive","R"),(4,"6P4V2","passive","R"),
            # NC 17-19 passive and on the bottom between the GND pins (owner, 2026-11-13): tied to GND so the top pour runs unbroken from the
            # caps to the EP; datasheet pin table: NC may be open or tied to any voltage between GND and IN; §9.2 layout example does the same
            (2,"NC (2)","no_connect","T"),(None,None,None,"T"),(None,None,None,"T"),(None,None,None,"T"),   # gaps keep pin 2 at x = -3.81 (placed position)
            (7,"GND","power_in","B"),(17,"NC (17)","passive","B"),(18,"NC (18)","passive","B"),(19,"NC (19)","passive","B"),(21,"GND","power_in","B")]))
PARTS.append(dict(name="TPS7A2033", ref="U", value="TPS7A2033PDBVR", fp="Package_TO_SOT_SMD:SOT-23-5", ds="tps7a20.pdf",
      mfr="Texas Instruments", mpn="TPS7A2033PDBVR", desc="300 mA low-noise LDO, fixed 3.3 V, SOT-23-5 (DBV), VIN up to 6.0 V recommended. Footprint: stock KiCad SOT-23-5 (the SamacSys copy was dropped 2026-12-18)",
      pins=[(1,"IN","power_in","L"),(3,"EN","input","L"),(5,"OUT","power_out","R"),(4,"N/C","no_connect","R"),(2,"GND","power_in","B")]))
PARTS.append(dict(name="TMP117", ref="U", value="TMP117AIDRVR", fp="radar:TI_DRV0006B_WSON-6_2x2mm", ds="tmp117.pdf",
      mfr="Texas Instruments", mpn="TMP117AIDRVR", desc="+-0.1 degC digital temperature sensor, I2C, 1.7-5.5 V, WSON-6 (DRV). ADD0 sets the address (Table 7-2: GND 0x48, V+ 0x49, SDA 0x4A, SCL 0x4B); ALERT open drain. Thermal pad not connected to GND, left unsoldered (datasheet section 10.1): the footprint has no exposed pad",
      pins=[(5,"V+","power_in","T"),(1,"SCL","input","L"),(6,"SDA","bidirectional","L"),(4,"ADD0","input","L"),(3,"ALERT","open_collector","R"),(2,"GND","power_in","B")]))   # RF card (owner, 2026-11-17: fitted); SNOSD82D Table 5-1
PARTS.append(dict(name="ROS-5776-119+", ref="U", value="ROS-5776-119+", fp="", ds="",
      mfr="Mini-Circuits", mpn="ROS-5776-119+", desc="Mini-Circuits VCO, NRND (PCN 2026-06-08): no longer used on the LO card (replaced by the V940ME03-LF, 2026-11-08), 16-pad surface-mount module; V-TUNE pin 2, RF-OUT pin 10, VCC pin 14, all other pads ground. footprint copy (SamacSys) dropped 2026-12-18, part unused",
      pins=[(2,"V-TUNE","input","L"),(14,"VCC","power_in","L"),(10,"RF_OUT","output","R")]+[(n,"GND","passive","B") for n in (1,3,4,5,6,7,8,9,11,12,13,15,16)]))
# Z-Comm V940ME03-LF (2026-11-08, owner): replaces the ROS-5776-119+ (NRND, Mini-Circuits PCN 2026-06-08) as the HMC431 alternative.
# Body width 35.56 mm = the ROS-5776 symbol, so V-TUNE/VCC/RF_OUT/GND land on the same sheet positions (relinked in place on the LO pll sheet).
PARTS.append(dict(name="V940ME03-LF", ref="U", value="V940ME03-LF", fp="radar:ZComm_MINI-14S-L", ds="_incoming/vco/zcomm_V940ME03-LF.pdf",
      mfr="Z-Communications", mpn="V940ME03-LF", w=35.56,
      desc="Z-Comm VCO 5725-5875 MHz over Vtune 0.5-4.5 V (85 MHz/V avg), +2 dBm (0..+4), 5 V / 26 mA, MINI-14S-L 12.7 x 12.7 x 3.3 mm. Pins per the datasheet pin configuration (Rev A1, p. 2): P1 Vt, P2 RF OUT, P3 Vcc, rest ground (all ground pads = pad 4)",
      pins=[(1,"V-TUNE","input","L"),(3,"VCC","power_in","L"),(2,"RF_OUT","output","R"),(4,"GND","passive","B")]))
PARTS.append(dict(name="HMC431LP4E", ref="U", value="HMC431LP4E", fp="Package_DFN_QFN:QFN-24-1EP_4x4mm_P0.5mm_EP2.8x2.8mm", ds="hmc431.pdf",
      mfr="Analog Devices (Hittite)", mpn="HMC431LP4E", stack=False,
      desc="5.5-6.1 GHz MMIC VCO, Vcc 3 V / 27 mA, QFN-24 4x4 mm. Pins per the datasheet Pin Descriptions table: 15 GND, 16 RFOUT (AC coupled), 20 Vcc, 22 VTUNE, paddle = RF/DC ground, all others N/C. Footprint = stock KiCad (drawn from this datasheet; paddle 2.8 mm = .110 in on the outline), matches the UltraLibrarian model (hw/lib/downloads/HMC431LP4E) within 0.04 mm",
      pins=[(22,"VTUNE","input","L"),(20,"VCC","power_in","L"),(None,None,None,"L")]+[(n,f"NC ({n})","no_connect","L") for n in [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]]
          +[(16,"RFOUT","output","R"),(None,None,None,"R")]+[(n,f"NC ({n})","no_connect","R") for n in [11, 12, 13, 14, 17, 18, 19, 21, 23, 24]]
          +[(15,"GND","power_in","B"),(25,"GND","power_in","B")]))
PARTS.append(_i9_part())
PARTS.append(dict(name="RJMG201K21120FR", ref="J", value="RJMG201K21120FR", fp="radar:Amphenol_RJMG201K21120FR", ds="ComponentLibs/LIB_RJMG201K21120FR.zip",
      mfr="Amphenol", mpn="RJMG201K21120FR", stack=False,
      desc="Amphenol RJ45 magjack, 1 port, through-hole, with 2 green LEDs. Single common centre-tap pin (TCT). Pin roles from the vendor symbol; datasheet not in the project (centre-tap and GND/shield pin use to be confirmed)",
      pins=[("P2","TD1+","passive","L"),("P3","TD1-","passive","L"),("P4","TD2+","passive","L"),("P5","TD2-","passive","L"),
            ("P7","TD3+","passive","L"),("P8","TD3-","passive","L"),("P9","TD4+","passive","L"),("P10","TD4-","passive","L"),
            ("P6","TCT","passive","R"),("P1","GND","passive","R"),("L1","K_GREEN_1","passive","R"),("L2","A_GREEN_1","passive","R"),
            ("L3","K_GREEN_2","passive","R"),("L4","A_GREEN_2","passive","R"),("MH1","SHIELD","passive","R"),("MH2","SHIELD","passive","R")]))

# Symbols must not have hidden pins, not even for duplicate signals such as several VSS pins (user rule, 2026-10-15): every pin is
# drawn. The parts below were generated with stacked pins (extra pins hidden) before that rule and keep their geometry so that the
# placed sheets stay valid; every new part gets stack=False unless it is added to this set on purpose.
LEGACY_STACKED = set()       # emptied 2026-11-05 (owner): every symbol draws every pin; the carrier sheets are updated by the owner in KiCad
# Symbols edited by hand in the KiCad symbol editor: write_symbols() keeps the existing text of these and never regenerates them.
# Mini-carrier (design/MINI_CARRIER_DESIGN_INPUT.md rev 0.1, 2026-12-08): parts without a stock KiCad symbol
PARTS.append(dict(name="TPS54231", ref="U", value="TPS54231D", fp="Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", ds="tps54231.pdf",
      mfr="Texas Instruments", mpn="TPS54231D", desc="2 A, 3.5-28 V non-synchronous buck, fixed 570 kHz, VREF 0.8 V, Eco-mode, SOIC-8 (D, no pad); needs an external Schottky and a 0.1 uF BOOT capacitor (SLUS851D pin table)",
      pins=[(2,"VIN","power_in","L"),(3,"EN","input","L"),(4,"SS","passive","L"),
            (1,"BOOT","passive","R"),(8,"PH","power_out","R"),(5,"VSENSE","input","R"),(6,"COMP","passive","R"),
            (7,"GND","power_in","B")]))
PARTS.append(dict(name="MCP6C04", ref="U", value="MCP6C04T-100E/CHY", fp="Package_TO_SOT_SMD:SOT-23-6", ds="mcp6c04.pdf",
      mfr="Microchip", mpn="MCP6C04T-100E/CHY", desc="Zero-drift high-side current-sense amplifier, gain 100 (-100 variant), VIP 3-52 V, VDD 2.0-5.5 V, 500 kHz, SOT-23-6 (DS20006179A)",
      pins=[(3,"+","input","L"),(4,"-","input","L"),(5,"VREF","input","B"),
            (1,"","output","R"),(6,"VDD","power_in","T"),(2,"VSS","power_in","B")],
      # op-amp triangle like the datasheet figures (owner, 2026-12-11): (num, x, y, angle, length) per pin; VIP "+", VIM "-",
      # VREF from below into the lower edge, VDD/VSS at x = -2.54 like the stock op-amps; every pin end on the triangle edge
      opamp=[(3,-10.16,2.54,0,2.54),(4,-10.16,-2.54,0,2.54),(1,10.16,0,180,2.54),
             (6,-2.54,10.16,270,5.08),(2,-2.54,-10.16,90,5.08),(5,2.54,-10.16,90,7.62)]))
PARTS.append(dict(name="TPS736xxDCQ", ref="U", value="TPS73633DCQR", fp="Package_TO_SOT_SMD:SOT-223-6", ds="tps736.pdf",
      mfr="Texas Instruments", mpn="TPS73633DCQR", desc="400 mA low-noise LDO, fixed 3.3 V (TPS73633), VIN 1.7-5.5 V, NR pin (0.1 uF: 30 uVrms), SOT-223-6 (DCQ): leads 1-5, tab = pin 6; GND on 3 and 6 (tps736.pdf Fig. 4-3, Table 4-1)",
      pins=[(1,"IN","power_in","L"),(5,"EN","input","L"),
            (2,"OUT","power_out","R"),(4,"NR","passive","R"),
            (3,"GND","power_in","B"),(6,"GND","power_in","B")]))

HAND_OWNED_SYMBOLS = {"AFE5801", "i9_SODIMM200"}      # i9_SODIMM200 since 2026-12-08: the function-ordered layout would swap pins 81/83 after the UART assignment fix of 2026-12-05, moving the carrier fpga sheet labels on a library update

# Stock KiCad symbols copied verbatim (same body and pin positions, so a placed stock symbol can be relinked without moving
# wires) with corrections: (stock library, stock symbol to copy (the base of an alias), new name, value, {pin: type}, datasheet, description)
STOCK_COPIES = [
    ("Regulator_Switching", "TPS62912", "TPS62913", "TPS62913RPUR", {"5": "open_collector"}, "tps62913.pdf",
     "TPS62913 3 A low-noise buck with ferrite-bead filter, 2.2 / 1 MHz, VQFN-HR-10 (RPU). Copy of the stock KiCad symbol "
     "(Regulator_Switching:TPS62912/TPS62913) with PG (pin 5) typed open drain: datasheet SLVSFP4B Table 5-1, p. 3, 'open-drain "
     "power-good output'; the stock symbol says output, which makes ERC flag the wired-AND PG_ALL (2026-11-06)."),
]

def stock_copy(lib, base, name, value, pintypes, ds, desc):
    import kicad_env
    s = open(os.path.join(kicad_env.share(), "symbols", lib + ".kicad_sym"), encoding="utf8").read()
    i = s.index(f'\n\t(symbol "{base}"'); j = s.find('\n\t(symbol "', i + 10); j = j if j > 0 else s.rindex(")")
    blk = s[i:j].replace(f'(symbol "{base}"', f'(symbol "{name}"').replace(f'(symbol "{base}_', f'(symbol "{name}_')
    blk = re.sub(r'(\(property "Value" )"[^"]*"', lambda m: f'{m.group(1)}"{value}"', blk, count=1)
    blk = re.sub(r'(\(property "Datasheet" )"[^"]*"', lambda m: f'{m.group(1)}"{DS}{ds}"', blk, count=1)
    blk = re.sub(r'(\(property "Description" )"[^"]*"', lambda m: f'{m.group(1)}"{desc}"', blk, count=1)
    for num, ty in pintypes.items():                    # pin blocks: (pin <type> <shape> ... (number "<num>" ...
        blk, n = re.subn(r'\(pin \w+ (\w+)((?:(?!\(pin ).)*?\(number "%s")' % re.escape(num), lambda m: f"(pin {ty} {m.group(1)}{m.group(2)}", blk, flags=re.S)
        assert n == 1, (name, num, n)
    return blk

def sym_opamp(p):
    """Op-amp style symbol: triangle (-7.62, +-7.62) to (7.62, 0), pin geometry from p["opamp"], names inside the body."""
    n = p["name"]
    geo = {g[0]: g[1:] for g in p["opamp"]}
    font = '\t\t\t\t\t(effects\n\t\t\t\t\t\t(font\n\t\t\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t\t\t)\n\t\t\t\t\t)\n'
    out = []
    for num, name, et, _ in p["pins"]:
        x, y, ang, ln = geo[num]
        out.append(f'\t\t\t(pin {et} line\n\t\t\t\t(at {x:.2f} {y:.2f} {ang})\n\t\t\t\t(length {ln})\n'
                   f'\t\t\t\t(name "{name}"\n{font}\t\t\t\t)\n\t\t\t\t(number "{num}"\n{font}\t\t\t\t)\n\t\t\t)\n')
    def prop(k, v, x, y, hide=False, just=""):
        return (f'\t\t(property "{k}" "{v}"\n\t\t\t(at {x:.2f} {y:.2f} 0)\n\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t)\n' +
                (f'\t\t\t\t(justify {just})\n' if just else '') + ('\t\t\t\t(hide yes)\n' if hide else '') + '\t\t\t)\n\t\t)\n')
    return (f'\t(symbol "{n}"\n\t\t(pin_names\n\t\t\t(offset 0.127)\n\t\t)\n\t\t(exclude_from_sim no)\n\t\t(in_bom yes)\n\t\t(on_board yes)\n' +
            prop("Reference", p["ref"], 5.08, 6.35, just="left") + prop("Value", p["value"], 5.08, -6.35, just="left") +
            prop("Footprint", p["fp"], 0, 0, True) + prop("Datasheet", DS + p["ds"], 0, 0, True) +
            prop("Description", p["desc"], 0, 0, True) + prop("MPN", p["mpn"], 0, 0, True) + prop("Manufacturer", p["mfr"], 0, 0, True) +
            f'\t\t(symbol "{n}_0_1"\n\t\t\t(polyline\n\t\t\t\t(pts\n\t\t\t\t\t(xy 7.62 0) (xy -7.62 7.62) (xy -7.62 -7.62) (xy 7.62 0)\n\t\t\t\t)\n'
            f'\t\t\t\t(stroke\n\t\t\t\t\t(width 0.254)\n\t\t\t\t\t(type default)\n\t\t\t\t)\n\t\t\t\t(fill\n\t\t\t\t\t(type background)\n\t\t\t\t)\n\t\t\t)\n\t\t)\n' +
            f'\t\t(symbol "{n}_1_1"\n' + "".join(out) + '\t\t)\n\t\t(embedded_fonts no)\n\t)\n')

def sym_text(p):
    if "opamp" in p: return sym_opamp(p)
    n = p["name"]
    pins = p["pins"]
    sides = {s: [] for s in "LRTB"}
    outs = set()
    for num, name, et, side in pins:
        if et == "power_out":                       # several pads of one output (OUT 1/20, 9/10): only the first drives, the rest are passive,
            if name in outs: et = "passive"         # else ERC reports power output against power output (2026-11-05, after unstacking)
            outs.add(name)
        sides[side].append((num, name, et))        # num None = a one-slot gap
    # stack identical names per side
    groups = {s: [] for s in "LRTB"}
    for s in "LRTB":
        for num, name, et in sides[s]:
            if num is None: groups[s].append(dict(num=None, name="", et="", extra=[])); continue
            for g in groups[s]:
                if p.get("stack", n in LEGACY_STACKED) and g["name"] == name and et in ("power_in", "power_out", "passive", "no_connect", "input", "open_collector") and g["et"] == et:
                    g["extra"].append(num); break
            else: groups[s].append(dict(num=num, name=name, et=et, extra=[]))
    nl, nr, nt, nb = (len(groups[s]) for s in "LRTB")
    maxname = lambda s: max([len(g["name"]) for g in groups[s]] + [4])
    w = max(nt, nb, 1) * 2.54 + 2.54
    w = max(w, (maxname("L") + maxname("R")) * 1.27 + 5.08)
    w = math.ceil(w / 2.54) * 2.54
    w = p.get("w", w)                               # fixed body width: keeps the pin positions of a symbol it replaces on a sheet
    h = max(nl, nr, 2) * 2.54 + 2.54
    if nt or nb: h = max(h, max(nl, nr) * 2.54 + (maxname("T") * 1.27 if nt else 0) + (maxname("B") * 1.27 if nb else 0) + 2.54)
    h = math.ceil(h / 2.54) * 2.54
    h = p.get("h", h)                               # fixed body height, same purpose as "w"
    hw_, hh = w / 2, h / 2
    out = []
    for s in "LRTB":
        k = len(groups[s])
        for i, g in enumerate(groups[s]):
            if g["num"] is None: continue
            if s in "LR":
                y = (k - 1) * 1.27 - i * 2.54
                x, ang = (-hw_ - 2.54, 0) if s == "L" else (hw_ + 2.54, 180)
            else:
                x = -(k - 1) * 1.27 + i * 2.54
                y, ang = (hh + 2.54, 270) if s == "T" else (-hh - 2.54, 90)
            def pin(num, hide, et):
                return (f'\t\t\t(pin {et} line\n\t\t\t\t(at {x:.2f} {y:.2f} {ang})\n\t\t\t\t(length 2.54)\n' + ('\t\t\t\t(hide yes)\n' if hide else '') +
                        f'\t\t\t\t(name "{g["name"]}"\n\t\t\t\t\t(effects\n\t\t\t\t\t\t(font\n\t\t\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t\t\t)\n\t\t\t\t\t)\n\t\t\t\t)\n'
                        f'\t\t\t\t(number "{num}"\n\t\t\t\t\t(effects\n\t\t\t\t\t\t(font\n\t\t\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t\t\t)\n\t\t\t\t\t)\n\t\t\t\t)\n\t\t\t)\n')
            out.append(pin(g["num"], False, g["et"]))
            for e in g["extra"]: out.append(pin(e, True, "passive"))
    def prop(k, v, x, y, hide=False):
        return (f'\t\t(property "{k}" "{v}"\n\t\t\t(at {x:.2f} {y:.2f} 0)\n\t\t\t(effects\n\t\t\t\t(font\n\t\t\t\t\t(size 1.27 1.27)\n\t\t\t\t)\n' +
                ('\t\t\t\t(hide yes)\n' if hide else '') + '\t\t\t)\n\t\t)\n')
    body = (f'\t(symbol "{n}"\n\t\t(exclude_from_sim no)\n\t\t(in_bom yes)\n\t\t(on_board yes)\n' +
            prop("Reference", p["ref"], 0, hh + 5.08) + prop("Value", p["value"], 0, -hh - 5.08) +
            prop("Footprint", p["fp"], 0, 0, True) + prop("Datasheet", DS + p["ds"], 0, 0, True) +
            prop("Description", p["desc"], 0, 0, True) + prop("MPN", p["mpn"], 0, 0, True) + prop("Manufacturer", p["mfr"], 0, 0, True) +
            f'\t\t(symbol "{n}_0_1"\n\t\t\t(rectangle\n\t\t\t\t(start {-hw_:.2f} {hh:.2f})\n\t\t\t\t(end {hw_:.2f} {-hh:.2f})\n\t\t\t\t(stroke\n\t\t\t\t\t(width 0.254)\n\t\t\t\t\t(type default)\n\t\t\t\t)\n\t\t\t\t(fill\n\t\t\t\t\t(type background)\n\t\t\t\t)\n\t\t\t)\n\t\t)\n' +
            f'\t\t(symbol "{n}_1_1"\n' + "".join(out) + '\t\t)\n\t\t(embedded_fonts no)\n\t)\n')
    return body

def _sym_block(txt, name):
    """Raw text of the top-level (symbol "name" ...) block of a symbol library, or None."""
    i = txt.find(f'\t(symbol "{name}"\n')
    if i < 0: return None
    depth, j, instr = 0, i, False
    while j < len(txt):
        c = txt[j]
        if c == '"' and txt[j - 1] != "\\": instr = not instr
        elif not instr:
            if c == "(": depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0: return txt[i:j + 1] + "\n"
        j += 1
    return None

def write_symbols():
    path = f"{HW}/lib/radar.kicad_sym"
    old = open(path, encoding="utf8").read() if os.path.exists(path) else ""
    header = '(kicad_symbol_lib\n\t(version 20241209)\n\t(generator "kicad_symbol_editor")\n\t(generator_version "9.0")\n'
    body, kept = "", []
    for p in PARTS:
        blk = _sym_block(old, p["name"]) if p["name"] in HAND_OWNED_SYMBOLS else None
        if blk: kept.append(p["name"]); body += blk
        else: body += sym_text(p)
    for c in STOCK_COPIES: body += stock_copy(*c) + "\n"   # KiCad 10 syntax like the kept blocks
    if kept or STOCK_COPIES:                           # the kept / copied blocks are in the KiCad 10 syntax: keep the header of the existing file
        header = old[:old.index("\n\t(symbol ")] + "\n"
        print(f"  hand-owned symbols kept from the existing library: {', '.join(kept)}")
    open(path, "w", encoding="utf8").write(header + body + ')\n')

# ------------------------------------------------------------------ footprints
def fp_text(name, descr, pads, body, court, tags="", pin1=None, attr="smd", model=None, silk=None, center=None, silk_box=None):
    """pads: (num, x, y, w, h, kind) ; body = (w, h) of the package outline; court = (w, h); center = (x, y) of body and courtyard
    when the origin is not the body centre (connectors). kinds: "pad" (SMD roundrect), "ep"/"rect" (SMD rect), "pad_b" (bottom side),
    "pth" (plated hole inside a pad: w = drill, h = copper dia), "tht"/"tht_rect" (through-hole pad: w = drill, h = copper dia), "npth" (w = drill)."""
    ox, oy = center or (0, 0)
    L = []
    a = L.append
    a(f'(footprint "{name}"\n\t(version 20241229)\n\t(generator "pcbnew")\n\t(generator_version "9.0")\n\t(layer "F.Cu")\n\t(descr "{descr}")\n\t(tags "{tags}")\n')
    def prop(k, v, y, layer, hide=False):
        a(f'\t(property "{k}" "{v}"\n\t\t(at 0 {y})\n\t\t(layer "{layer}")\n' + ('\t\t(hide yes)\n' if hide else '') +
          f'\t\t(uuid "{uid(name, k)}")\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1 1)\n\t\t\t\t(thickness 0.15)\n\t\t\t)\n\t\t)\n\t)\n')
    bw, bh = body; cw, ch = court
    prop("Reference", "REF**", -ch / 2 - 1 + oy, "F.SilkS")
    prop("Value", name, ch / 2 + 1 + oy, "F.Fab")
    prop("Datasheet", "", 0, "F.Fab", True)
    a(f'\t(attr {attr})\n')
    n = [0]
    def line(x1, y1, x2, y2, layer, w):
        n[0] += 1
        if center: x1, y1, x2, y2 = x1 + ox, y1 + oy, x2 + ox, y2 + oy
        a(f'\t(fp_line\n\t\t(start {x1:.3f} {y1:.3f})\n\t\t(end {x2:.3f} {y2:.3f})\n\t\t(stroke\n\t\t\t(width {w})\n\t\t\t(type default)\n\t\t)\n\t\t(layer "{layer}")\n\t\t(uuid "{uid(name, "l", n[0])}")\n\t)\n')
    def rect(x1, y1, x2, y2, layer, w):
        for (p, q) in (((x1, y1), (x2, y1)), ((x2, y1), (x2, y2)), ((x2, y2), (x1, y2)), ((x1, y2), (x1, y1))): line(*p, *q, layer, w)
    rect(-bw / 2, -bh / 2, bw / 2, bh / 2, "F.Fab", 0.1)
    rect(-cw / 2, -ch / 2, cw / 2, ch / 2, "F.CrtYd", 0.05)
    # silkscreen: corner ticks outside the pads is layout-dependent; keep body corner marks only
    t = min(bw, bh) * 0.25
    if silk_box:                                # (w, h): silk rectangle around body and pads (pads reach beyond the body corner marks)
        rect(-silk_box[0] / 2, -silk_box[1] / 2, silk_box[0] / 2, silk_box[1] / 2, "F.SilkS", 0.12)
    if silk:                                    # (x, y): top and bottom edge lines from -x to x at -y and y (pads under the side edges)
        sxm, sym = silk
        line(-sxm, -sym, sxm, -sym, "F.SilkS", 0.12); line(-sxm, sym, sxm, sym, "F.SilkS", 0.12)
    for sx in (() if silk or silk_box else (-1, 1)):
        for sy in (-1, 1):
            if (sx, sy) == (-1, -1): continue
            line(sx * bw / 2, sy * bh / 2, sx * (bw / 2 - t), sy * bh / 2, "F.SilkS", 0.12)
            line(sx * bw / 2, sy * bh / 2, sx * bw / 2, sy * (bh / 2 - t), "F.SilkS", 0.12)
    if not silk and not silk_box:
        line(-bw / 2, -bh / 2, -bw / 2 + t, -bh / 2, "F.SilkS", 0.12); line(-bw / 2, -bh / 2, -bw / 2, -bh / 2 + t, "F.SilkS", 0.12)
    if pin1:
        px, py = pin1
        n[0] += 1
        a(f'\t(fp_circle\n\t\t(center {px:.3f} {py:.3f})\n\t\t(end {px + 0.15:.3f} {py:.3f})\n\t\t(stroke\n\t\t\t(width 0.12)\n\t\t\t(type default)\n\t\t)\n\t\t(fill yes)\n\t\t(layer "F.SilkS")\n\t\t(uuid "{uid(name, "c")}")\n\t)\n')
    seen = set()
    for num, x, y, w, h, kind in pads:
        if kind == "pth":                                               # plated hole inside a ground pad (vendor land patterns): w = drill, h = copper dia
            a(f'\t(pad "{num}" thru_hole circle\n\t\t(at {x:.3f} {y:.3f})\n\t\t(size {h:.3f} {h:.3f})\n\t\t(drill {w:.3f})\n\t\t(layers "*.Cu")\n\t\t(remove_unused_layers no)\n\t\t(uuid "{uid(name, "h", num, x, y)}")\n\t)\n')
            continue
        if kind in ("tht", "tht_rect"):                                 # through-hole pad: w = drill, h = copper diameter
            a(f'\t(pad "{num}" thru_hole {"rect" if kind == "tht_rect" else "circle"}\n\t\t(at {x:.3f} {y:.3f})\n\t\t(size {h:.3f} {h:.3f})\n\t\t(drill {w:.3f})\n\t\t(layers "*.Cu" "*.Mask")\n\t\t(remove_unused_layers no)\n\t\t(uuid "{uid(name, "t", num)}")\n\t)\n')
            continue
        if kind == "npth":                                              # non-plated hole: w = drill
            a(f'\t(pad "{num}" np_thru_hole circle\n\t\t(at {x:.3f} {y:.3f})\n\t\t(size {w:.3f} {w:.3f})\n\t\t(drill {w:.3f})\n\t\t(layers "*.Cu" "*.Mask")\n\t\t(uuid "{uid(name, "n", num)}")\n\t)\n')
            continue
        shape = "rect" if kind in ("ep", "rect") else "roundrect"
        extra = "" if kind in ("ep", "rect") else "\n\t\t(roundrect_rratio 0.2)"
        side = "B" if kind.endswith("_b") else "F"                      # "pad_b": bottom-side pad (edge-launch connectors straddle the board)
        a(f'\t(pad "{num}" smd {shape}\n\t\t(at {x:.3f} {y:.3f})\n\t\t(size {w:.3f} {h:.3f})\n\t\t(layers "{side}.Cu" "{side}.Mask" "{side}.Paste"){extra}\n\t\t(uuid "{uid(name, "p", num) if num not in seen else uid(name, "p", num, x, y, side)}")\n\t)\n')
        seen.add(num)                                                   # repeated pad numbers get a position-based uuid; first ones keep the legacy uuid
    if model:
        a(f'\t(model "{model[0]}"\n\t\t(offset\n\t\t\t(xyz {model[2] if len(model) > 2 else '0 0 0'})\n\t\t)\n\t\t(scale\n\t\t\t(xyz 1 1 1)\n\t\t)\n\t\t(rotate\n\t\t\t(xyz {model[1]})\n\t\t)\n\t)\n')
    a(')\n')
    return "".join(L)

def qfn_ring(per_side, pitch, pad_w, pad_l, span, ep):
    """KiCad-style ring: pin 1 at the top of the left side, counter-clockwise (top view). span = outer edge to outer edge."""
    R = span / 2 - pad_l / 2
    pads = []; num = 1
    k = per_side; off = (k - 1) * pitch / 2
    for i in range(k): pads.append((num, -R, -off + i * pitch, pad_l, pad_w, "pad")); num += 1       # left, top->bottom
    for i in range(k): pads.append((num, -off + i * pitch, R, pad_w, pad_l, "pad")); num += 1       # bottom, left->right
    for i in range(k): pads.append((num, R, off - i * pitch, pad_l, pad_w, "pad")); num += 1        # right, bottom->top
    for i in range(k): pads.append((num, off - i * pitch, -R, pad_w, pad_l, "pad")); num += 1       # top, right->left
    pads.append((num, 0, 0, ep, ep, "ep"))
    return pads

UNV = "UNVERIFIED transcription of the Mini-Circuits case-style drawing; check against the datasheet/PL layout before ordering PCBs. "
FOOTPRINTS = {
 "MCL_DQ1225_QFN-12-1EP_3x3mm": dict(descr="Case DQ1225 (PMA3-83LN+): 3.00 x 3.00 mm, 12 pads 0.51 x 0.25 at 0.51 pitch, outer span 3.23, paddle 1.52 (DQ1225 drawing; pad length 0.51 also measured in PL-456, 2026-11-07, was 0.60 assumed). PL-456 adds 6 plugged 0.30 mm vias in the paddle and 0.25 mm ground vias around: place them at layout.",
     pads=qfn_ring(3, 0.51, 0.25, 0.51, 3.23, 1.52), body=(3.0, 3.0), court=(3.9, 3.9), tags="Mini-Circuits DQ1225 QFN12 PMA3", pin1=(-1.9, -0.8)),
 "MCL_MT1818_QFN-12-1EP_2x2mm": dict(descr=UNV + "Case MT1818 (JSW2-63DR+): 2.00 x 2.00 mm; land pattern from the case table: pad width 0.20 (M), length 0.44 (N), pitch 0.50 (G), outer span 2.29 (K/L), paddle 0.76 (P/Q).",
     pads=qfn_ring(3, 0.50, 0.20, 0.44, 2.29, 0.76), body=(2.0, 2.0), court=(2.9, 2.9), tags="Mini-Circuits MT1818 QFN12 JSW2", pin1=(-1.4, -0.9)),
 "MCL_DG983-3_QFN-20-1EP_4x4mm": dict(descr=UNV + "Case DG983-3 (HSWA2-63DR+): 4.00 x 4.00 mm; land pattern from the case table: pad width 0.31 (P), length 0.60 (Q), pitch 0.50 (K), outer span 4.20 (L/M), paddle 2.05 (N/R).",
     pads=qfn_ring(5, 0.50, 0.31, 0.60, 4.20, 2.05), body=(4.0, 4.0), court=(4.9, 4.9), tags="Mini-Circuits DG983 QFN20 HSWA2", pin1=(-2.5, -1.4)),
}
def _dz():
    pads = []
    for i in range(5): pads.append((1 + i, -2.54 + 1.27 * i, 2.35, 0.89, 2.16, "pad"))      # 1-5 bottom, left->right
    for i in range(5): pads.append((6 + i, 2.54 - 1.27 * i, -2.35, 0.89, 2.16, "pad"))      # 6-10 top, right->left
    return pads
FOOTPRINTS["MCL_DZ1650"] = dict(descr=UNV + "Case DZ1650 (MAC-60LH+): body 7.62 x 6.35 mm; land pattern: 2 rows of 5 pads, pitch 1.27, pad 0.89 x 2.16 (M, K), outer span 6.86 (L). Pins 1-5 on the bottom row left to right, 6-10 on the top row right to left (outline top view).",
     pads=_dz(), body=(7.62, 6.35), court=(8.0, 7.6), tags="Mini-Circuits DZ1650 mixer MAC", pin1=(-3.4, 3.4))
def _dz885():
    pads = []
    for i in range(5): pads.append((1 + i, -2.54 + 1.27 * i, 2.68, 0.76, 2.16, "pad"))
    for i in range(5): pads.append((6 + i, 2.54 - 1.27 * i, -2.68, 0.76, 2.16, "pad"))
    return pads
FOOTPRINTS["MCL_DZ885"] = dict(descr="Case DZ885 (MCA1-60LH+): body 7.62 x 6.35 mm; land pattern: 2 rows of 5 pads, pitch 1.27, pad 0.76 x 2.16 (M, K), outer span 7.52 (L). Pins 1-5 bottom row left to right, 6-10 top row right to left. Checked against the MCA1-60LH+ datasheet p. 1 (outline drawing and Suggested PCB Layout PL-045), 2026-11-17. DZ1650 (MAC-60LH+) has the same pads but a 6.86 mm span and 0.89 mm width.",
     pads=_dz885(), body=(7.62, 6.35), court=(8.4, 8.2), tags="Mini-Circuits DZ885 mixer MCA1", pin1=(-3.4, 3.7))
def _fv():
    return ([(1, -1.815, 0, 0.99, 0.61, "pad"), (2, 0, 0.99, 1.75, 1.04, "pad"), (3, 1.815, 0, 0.99, 0.61, "pad"), (4, 0, -0.99, 1.75, 1.04, "pad")]
            + [(n, sx * 0.56, y, 0.30, 0.53, "pth") for n, y in ((2, 0.99), (4, -0.99)) for sx in (-1, 1)])   # FV1206-4 N = 0.33 in the drawing; 0.30 drill (owner, 2026-11-13); near the pad ends (not dimensioned)
FOOTPRINTS["MCL_FV1206-4"] = dict(descr=UNV + "Case FV1206-4 land pattern (BFCN-5750+; also used for LFCN-6000+, whose own letters were ambiguous): body 3.20 x 1.60 mm, end pads 0.99 x 0.61 at +-1.815, ground pads 1.75 x 1.04 at y +-0.99, two 0.30 mm plated holes per ground pad near its ends (drawing: 0.33; 0.30 by owner decision 2026-11-13) (x +-0.56: position estimated, the drawing does not dimension it; 2026-11-07).",
     pads=_fv(), body=(3.2, 1.6), court=(5.0, 3.3), tags="Mini-Circuits FV1206 filter LFCN BFCN", pin1=(-1.2, -0.5))

def _pwp():
    pads = []
    for i in range(8): pads.append((1 + i, -2.9, -2.275 + 0.65 * i, 1.5, 0.45, "pad"))
    for i in range(8): pads.append((9 + i, 2.9, 2.275 - 0.65 * i, 1.5, 0.45, "pad"))
    pads.append((17, 0, 0, 2.48, 3.4, "ep"))
    return pads
FOOTPRINTS["TI_PWP0016D_HTSSOP-16-1EP"] = dict(descr="TI PWP0016D example land pattern (LM53603 datasheet, land pattern example, PDF p. 38): 16 pads 1.5 x 0.45 at 0.65 pitch, pad-row centres 5.8 apart (pads +-2.15..+-3.65; leads 6.2-6.6 tip to tip, p. 37), thermal pad 2.48 x 3.4 (the metal pad may be enlarged, note 9; add thermal vias per the layout). Fixed 2026-11-21: the rows were at +-2.15 (5.8 read as the outer span; caught by the owner in the JLC preview). Stock KiCad HTSSOP-16-1EP_4.4x5mm: +-2.8625.",
     pads=_pwp(), body=(4.4, 5.0), court=(7.8, 5.6), tags="TI PWP0016 HTSSOP16 LM53603", pin1=(-4.05, -2.275), silk=(1.95, 2.61))
FOOTPRINTS["Crystek_CCHD-950_9x14mm"] = dict(descr="Crystek CCHD-950 9 x 14 mm SMD oscillator, 4 pads: 1 NC, 2 GND, 3 OUT, 4 Vdd. Datasheet suggested pad layout (CCHD-950 rev R p. 2): pads 1.27 x 2.28 mm, 5.08 mm apart horizontally, pad rows 7.11 mm centre to centre (inner edges 4.83 mm apart); outer pad edge extended to 0.5 mm past the 9.14 mm body for hand soldering (owner, 2026-12-23), so pads 1.27 x 2.655 at y +-3.7425. Fixed 2026-12-23: the rows were 4.83 mm apart (7.11 read as the overall span; caught by the owner on the assembled carrier). Pin assignment checked on the board: the datasheet pad drawing is a bottom view.",
     pads=[(1, -2.54, 3.7425, 1.27, 2.655, "pad"), (2, 2.54, 3.7425, 1.27, 2.655, "pad"), (3, 2.54, -3.7425, 1.27, 2.655, "pad"), (4, -2.54, -3.7425, 1.27, 2.655, "pad")],
     body=(14.2, 9.14), court=(15.0, 10.8), tags="Crystek CCHD-950 oscillator 9x14", pin1=(-6.2, 3.7))

FOOTPRINTS["TI_DRV0006B_WSON-6_2x2mm"] = dict(descr="TI DRV0006B WSON-6, 2 x 2 mm, 0.65 mm pitch, TI example board layout (TMP117 datasheet SNOSD82D p. 41): 6 pads 0.45 x 0.30 mm, row centres 1.95 mm apart, no exposed-pad land (the TMP117 thermal pad stays unsoldered for accuracy, section 10.1). Pins 1-3 left column top to bottom, 4-6 right column bottom to top.",
     pads=[(1, -0.975, -0.65, 0.45, 0.30, "pad"), (2, -0.975, 0, 0.45, 0.30, "pad"), (3, -0.975, 0.65, 0.45, 0.30, "pad"),
           (4, 0.975, 0.65, 0.45, 0.30, "pad"), (5, 0.975, 0, 0.45, 0.30, "pad"), (6, 0.975, -0.65, 0.45, 0.30, "pad")],
     body=(2.0, 2.0), court=(2.9, 2.6), tags="TI WSON DRV0006B TMP117", pin1=(-1.45, -1.1))
FOOTPRINTS["Murata_MM8130-2600_SWF"] = dict(descr="Murata MM8130-2600 SWF coaxial switch connector, 2.5 x 2.5 mm. Pads from the catalogue standard pattern (Murata O30E, p. 8): side lands 0.75 x 0.80 at +-1.025, +-0.95 (outer/inner 2.80/1.30 horizontally, 2.70/1.10 vertically), centre lands 0.50 x 0.58 at +-1.16 (inner gap 1.74, outer 2.90). Pad 1 = IN (top), 2 = OUT (bottom), 3-6 ground; the catalogue does not tie IN/OUT to a pattern land (assignment from the vendor model, to be confirmed on a part). 3D model: lib/3d/MM8130-2600RB8.stp, rotation as supplied by the vendor: check it in the 3D viewer. Keep the 50 ohm lines to pads 1 and 2 matched to the catalogue pattern. Courtyard 3.4 x 3.4 mm (owner, 2026-11-12): 0.25 mm beyond the copper. Probe MXHS83QH3000 (owner's choice): dia. 3.2 mm for the lowest 3.1 mm, 3.4 mm up to 12 mm, 4.3 / 5.8 mm and the right-angle head above (20.1 mm overall), so parts up to 12 mm tall (can walls with lids) may sit at the courtyard edge; nothing taller than 12 mm within 2.9 mm of the centre. (MXHS83QE3000, not chosen: dia. 4.3 mm from 3.1 mm up, would need tall parts >= 2.15 mm from the centre.)",
     pads=[(1, 0.0, -1.16, 0.5, 0.58, "pad"), (2, 0.0, 1.16, 0.5, 0.58, "pad"), (3, 1.025, 0.95, 0.75, 0.8, "pad"), (4, 1.025, -0.95, 0.75, 0.8, "pad"), (5, -1.025, -0.95, 0.75, 0.8, "pad"), (6, -1.025, 0.95, 0.75, 0.8, "pad")],
     body=(2.5, 2.5), court=(3.4, 3.4), tags="Murata MM8130 coax switch connector", pin1=(0.0, -1.95),
     model=("${KIPRJMOD}/../../private/hw/lib/3d/MM8130-2600RB8.stp", "0 0 -90"))

FOOTPRINTS["TI_RPW0010A_VQFN-HR-10"] = dict(descr="TI RPW0010A (VQFN-HR, 2 x 2 mm) for TPS25947. Pads from the TI land pattern example (TPS25947 datasheet, RPW0010A Example Board Layout, 4225183/A): side pads 0.6 long at x +-0.9 (pins 1/4/7/10 0.3 tall at y +-0.7, pins 2/3/8/9 0.25 tall at y +-0.225), centre pads 0.3 x 2.4 at x +-0.25; each L-shaped corner pad = the pin rectangle + a 0.25 x 0.35 leg at x +-0.725 reaching y +-1.2 (pads 11-14: 11->1, 12->4, 13->7, 14->10). R0.05 corners not modelled. 3D rotation (-90 0 0) as supplied: check in the 3D viewer.",
     pads=[(1, -0.9, -0.7, 0.6, 0.3, "ep"), (2, -0.9, -0.225, 0.6, 0.25, "ep"), (3, -0.9, 0.225, 0.6, 0.25, "ep"), (4, -0.9, 0.7, 0.6, 0.3, "ep"),
           (5, -0.25, 0.0, 0.3, 2.4, "ep"), (6, 0.25, 0.0, 0.3, 2.4, "ep"),
           (7, 0.9, 0.7, 0.6, 0.3, "ep"), (8, 0.9, 0.225, 0.6, 0.25, "ep"), (9, 0.9, -0.225, 0.6, 0.25, "ep"), (10, 0.9, -0.7, 0.6, 0.3, "ep"),
           (11, -0.725, -1.025, 0.25, 0.35, "ep"), (12, -0.725, 1.025, 0.25, 0.35, "ep"), (13, 0.725, 1.025, 0.25, 0.35, "ep"), (14, 0.725, -1.025, 0.25, 0.35, "ep")],
     body=(2.0, 2.0), court=(4.4, 4.4), tags="TI RPW0010A VQFN-HR TPS25947 eFuse", pin1=(-1.6, -0.75),
     model=("${KIPRJMOD}/../../private/hw/lib/3d/TPS259470ARPWR.stp", "-90 0 0"))


VEND = "Pad pattern cross-checked against the Mouser/SamacSys vendor model (hw/tools/compare_fp.py). "
def _upd(name, descr_prefix=None, model=None, drop_unv=False):
    d = FOOTPRINTS[name]
    if drop_unv: d["descr"] = d["descr"].replace(UNV, "")
    if descr_prefix: d["descr"] = descr_prefix + d["descr"]
    if model: d["model"] = model
_upd("MCL_MT1818_QFN-12-1EP_2x2mm", VEND + "Identical to the vendor pads. ", ("${KIPRJMOD}/../../private/hw/lib/3d/JSW2-63DR+.stp", "0 0 0"), True)
_upd("MCL_DG983-3_QFN-20-1EP_4x4mm", VEND + "Identical to the vendor pads. ", ("${KIPRJMOD}/../../private/hw/lib/3d/HSWA2-63DR+.stp", "0 -90 0", "0 0 0.02"), True)
_upd("MCL_FV1206-4", VEND + "BFCN-5750+: matches (ground pads differ by 0.025 mm at the inner edge). Not valid for LFCN-6000+ (own footprint). ", ("${KIPRJMOD}/../../private/hw/lib/3d/BFCN-5750+.stp", "0 0 0"), True)
_upd("MCL_DQ1225_QFN-12-1EP_3x3mm", "The SamacSys vendor model is generic IPC (pads 0.85 x 0.30, 3.75 mm outer span) and not used. ", ("${KIPRJMOD}/../../private/hw/lib/3d/PMA3-83LN+.stp", "0 0 0"), False)
FOOTPRINTS["MCL_FV1206_LFCN"] = dict(descr=VEND + "LFCN-6000+ (case FV1206, NOT the FV1206-4 pattern): end pads 1.04 x 1.80 at +-1.625 (outer span 4.29 = G, inner gap 2.21 = H, height 1.80 = P), ground pads 0.61 x 1.25 at y +-0.928 (width J = 0.61, gap between them L = 0.61, overall height 3.10 = K). Decoded from the datasheet letters; the vendor pads agree. One 0.30 mm plated hole centred in each ground pad (FV1206 N; 2026-11-07).",
     pads=[(1, -1.625, 0, 1.04, 1.80, "pad"), (2, 0, 0.928, 0.61, 1.25, "pad"), (3, 1.625, 0, 1.04, 1.80, "pad"), (4, 0, -0.928, 0.61, 1.25, "pad"),
           (2, 0, 0.928, 0.30, 0.50, "pth"), (4, 0, -0.928, 0.30, 0.50, "pth")],      # FV1206 N = 0.30, one per ground pad (2026-11-07)
     body=(3.2, 1.6), court=(4.8, 3.4), tags="Mini-Circuits FV1206 LFCN filter", pin1=(-1.3, -0.5),
     model=("${KIPRJMOD}/../../private/hw/lib/3d/LFCN-6000+.stp", "0 0 0", "0 0 0.47"))

# Cinch/Johnson 142-0701-801 end-launch SMA for 0.062" boards (datasheet p. 4, PCB layout table): ground pads between C = 0.250" and D = 0.440" (2.41 mm wide),
# E = 0.200" (5.08 mm) long from the board edge, on both faces (the four legs straddle the board). Origin at the pad centre; board edge at y = -2.54.
FOOTPRINTS["Cinch_142-0701-801_EdgeLaunch"] = dict(descr="Cinch/Johnson 142-0701-801 SMA end-launch jack, 0.062 in (1.57 mm) board, 0-18 GHz. Ground pads from the datasheet layout table (p. 4): 2.41 x 5.08 mm, inner edges 6.35 mm apart, on F.Cu and B.Cu. "
     "Board edge at y = -2.54 (top edge of the pads); the connector body overhangs the edge by about 10 mm. Centre pad 0.90 mm wide (pin dia 0.76): the vendor width B = 0.090 in belongs to a 2-layer microstrip launch; "
     "on the 4-layer stack the launch (L2/L3 cut-back under the pad, taper) is designed at layout and checked with openEMS / a coupon. Add the ground stitching vias at the pad ends per the drawing.",
     pads=[(1, 0.0, 0.0, 0.90, 5.08, "pad"), (2, -4.382, 0.0, 2.41, 5.08, "pad"), (2, 4.382, 0.0, 2.41, 5.08, "pad"), (2, -4.382, 0.0, 2.41, 5.08, "pad_b"), (2, 4.382, 0.0, 2.41, 5.08, "pad_b")],
     body=(11.18, 5.08), court=(12.2, 6.0), tags="SMA end launch edge Cinch Johnson 142-0701-801")

# LO card Wilkinson W0/W2 as a 3-pad net tie (use with Device:NetTie_3_Tee: pins 1/2 = arm ends (left/right), 3 = input), 2026-11-08.
# Geometry = the openEMS model design/openems/wilkinson_ems.py (wilk --arm 7.15 --mask, LO_DESIGN_INPUT.md §5) and its drawing
# draw_wilkinson.py: keep the three in step. Origin = ring centre, input at the bottom (+y), resistor at the top (-y), top view.
WILK = dict(arm=7.15, w70=0.164, w50=0.358, pad=(0.54, 0.64), pitch=1.02, up=1.0, keep=1.0)
def wilkinson_fp(name):
    g = WILK; w70, w50 = g["w70"], g["w50"]; pw, pl = g["pad"]; p2 = g["pitch"] / 2
    R = g["arm"] / math.pi
    for _ in range(30): R = g["arm"] / (math.pi - math.asin(p2 / R))
    d = math.asin(p2 / R); py = R * math.cos(d); yt = py + pl / 2 + g["up"]; rk = R + w70 / 2 + g["keep"]
    descr = (f"Printed Wilkinson splitter for 5.8 GHz on JLC04161H-7628 (L1 over L2, solder mask on), net tie for Device:NetTie_3_Tee. "
             f"Two semicircular 70.7 ohm arms {w70} mm wide, {g['arm']} mm along the centreline from the junction to the resistor pad centre "
             f"(ring centreline diameter {2 * R:.3f} mm); pads 1/2 = the R_0402_1005Metric lands at +-{p2:.2f} (copper only: the resistor footprint "
             f"brings mask and paste) plus {w50} mm 50 ohm stubs to y = -{yt:.3f} (route the outputs outwards from the stub ends); pad 3 = 50 ohm input "
             f"at the junction (+y). Place the 100 ohm 0402 resistor at (0, -{py:.3f}), rotation 0. F.Cu keep-out {g['keep']} mm around the arms and the stubs "
             f"(no pour, no vias; the model had no pour at all). Simulated in openEMS 2026-11-07 (design/openems, LO_DESIGN_INPUT.md section 5); square output bends as simulated.")
    L = []; a = L.append; n = [0]
    def u(*k): n[0] += 1; return uid(name, *k, n[0])
    a(f'(footprint "{name}"\n\t(version 20241229)\n\t(generator "pcbnew")\n\t(generator_version "9.0")\n\t(layer "F.Cu")\n\t(descr "{descr}")\n\t(tags "Wilkinson splitter net tie 5.8GHz RF")\n')
    for k, v, y, hide in (("Reference", "REF**", rk + 0.8, False), ("Value", name, rk + 1.6, True), ("Datasheet", "", 0, True), ("Description", "", 0, True)):
        a(f'\t(property "{k}" "{v}"\n\t\t(at 0 {y:.3f} 0)\n\t\t(layer "F.Fab")\n' + ('\t\t(hide yes)\n' if hide else '') +
          f'\t\t(uuid "{uid(name, k)}")\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 0.6 0.6)\n\t\t\t\t(thickness 0.1)\n\t\t\t)\n\t\t)\n\t)\n')
    a('\t(attr exclude_from_pos_files exclude_from_bom allow_missing_courtyard)\n\t(net_tie_pad_groups "1, 2, 3")\n\t(duplicate_pad_numbers_are_jumpers no)\n')
    xy = lambda t: (R * math.cos(t), -R * math.sin(t))              # angle t counter-clockwise from +x, KiCad y down
    for s in (1, -1):                                               # right arm (to pad 2), left arm (to pad 1): junction -> pad centre
        (x0, y0), (xm, ym), (x1, y1) = xy(-math.pi / 2), xy(-d / 2), xy(math.pi / 2 - d)
        a(f'\t(fp_arc\n\t\t(start {s * x0:.4f} {y0:.4f})\n\t\t(mid {s * xm:.4f} {ym:.4f})\n\t\t(end {s * x1:.4f} {y1:.4f})\n\t\t(stroke\n\t\t\t(width {w70})\n\t\t\t(type solid)\n\t\t)\n\t\t(layer "F.Cu")\n\t\t(uuid "{u("arc")}")\n\t)\n')
    a(f'\t(fp_rect\n\t\t(start -0.5 {-py - 0.25:.4f})\n\t\t(end 0.5 {-py + 0.25:.4f})\n\t\t(stroke\n\t\t\t(width 0.05)\n\t\t\t(type dash)\n\t\t)\n\t\t(fill no)\n\t\t(layer "F.Fab")\n\t\t(uuid "{u("body")}")\n\t)\n')
    a(f'\t(fp_circle\n\t\t(center 0 0)\n\t\t(end {R:.4f} 0)\n\t\t(stroke\n\t\t\t(width 0.05)\n\t\t\t(type dash)\n\t\t)\n\t\t(fill no)\n\t\t(layer "F.Fab")\n\t\t(uuid "{u("ring")}")\n\t)\n')
    pad = lambda num, x, y, w, h: a(f'\t(pad "{num}" smd rect\n\t\t(at {x:.4f} {y:.4f})\n\t\t(size {w:.4f} {h:.4f})\n\t\t(layers "F.Cu")\n\t\t(uuid "{u("pad", num)}")\n\t)\n')
    for num, s in ((1, -1), (2, 1)):
        pad(num, s * p2, -py, pw, pl)                                                  # resistor land
        pad(num, s * p2, -(py + yt + w50 / 2) / 2, w50, yt + w50 / 2 - py)              # 50 ohm stub from the land centre up to the bend
    pad(3, 0, R - w70 / 2 + 0.2, w50, 0.4)                                              # input: top edge on the arm centre line + w/2, as in the model
    xr, ytop = p2 + w50 / 2 + g["keep"], yt + w50 / 2 + g["keep"]           # keep-out = disc around the arms + box around the output stubs
    ta = math.acos(xr / rk)                                                  # angle (y up) where the disc meets the box sides
    ang = [math.pi - ta + (2 * math.pi - (math.pi - 2 * ta)) * i / 64 for i in range(65)]   # from the top-left round to the top-right
    poly = [(rk * math.cos(t), -rk * math.sin(t)) for t in ang] + [(xr, -ytop), (-xr, -ytop)]
    pts = " ".join(f"(xy {x:.4f} {y:.4f})" for x, y in poly)
    a(f'\t(zone\n\t\t(net 0)\n\t\t(net_name "")\n\t\t(layer "F.Cu")\n\t\t(uuid "{u("keepout")}")\n\t\t(name "Wilkinson keep-out")\n\t\t(hatch edge 0.5)\n\t\t(connect_pads\n\t\t\t(clearance 0)\n\t\t)\n'
      '\t\t(min_thickness 0.25)\n\t\t(filled_areas_thickness no)\n\t\t(keepout\n\t\t\t(tracks allowed)\n\t\t\t(vias not_allowed)\n\t\t\t(pads allowed)\n\t\t\t(copperpour not_allowed)\n\t\t\t(footprints allowed)\n\t\t)\n'
      f'\t\t(placement\n\t\t\t(enabled no)\n\t\t\t(sheetname "")\n\t\t)\n\t\t(fill\n\t\t\t(thermal_gap 0.5)\n\t\t\t(thermal_bridge_width 0.5)\n\t\t)\n\t\t(polygon\n\t\t\t(pts\n\t\t\t\t{pts}\n\t\t\t)\n\t\t)\n\t)\n')
    a('\t(embedded_fonts no)\n)\n')
    return "".join(L)

# Z-Comm MINI-14S / -L castellated VCO module (V940ME03-LF; same outline as V940ME24/28), from the "Recommended Footprint" and "Physical
# Dimensions" drawings of the V940ME03-LF datasheet (Rev A1, p. 2; inches, tol +-0.010). Top view, origin = body centre, KiCad y down.
def zcomm_mini14s_fp(name):
    IN = 25.4; c = lambda xi, yi: ((xi - 0.25) * IN, -(yi - 0.25) * IN)          # drawing coordinates (in, lower-left origin, y up) -> mm
    live = {1: (0.215, 0.000), 2: (0.280, 0.500), 3: (0.000, 0.315)}             # P1 Vt (bottom), P2 RF OUT (top), P3 Vcc (left)
    gnd = [(0.000, y) for y in (0.090, 0.215, 0.415)] + [(0.500, y) for y in (0.090, 0.215, 0.315, 0.415)] + \
          [(x, 0.500) for x in (0.080, 0.180)] + [(x, 0.000) for x in (0.115, 0.300)]
    PW, PL = 0.060 * IN, 0.070 * IN                                               # edge pads 0.060 wide (TYP), 0.070 long, centred on the edge
    descr = (UNV.replace("Mini-Circuits case-style drawing", "Z-Comm datasheet drawing") +
             "Z-Comm MINI-14S(-L) VCO module 12.70 x 12.70 mm (V940ME03-LF: MINI-14S-L, 3.30 mm high). From the datasheet Recommended Footprint "
             "(Rev A1, p. 2): castellations on the 0.500 in edges, pads 0.060 x 0.070 in centred on the edge; P1 Vt bottom (x 0.215 in), P2 RF OUT top "
             "(x 0.280 in), P3 Vcc left (y 0.315 in), the other 11 edge pads and the ground plane (0.030 in inside the edge, cut back >= 0.030 in from "
             "the live pads) = pad 4, no paste on the plane except 9 windows of 2 x 2 mm (starting point for the stencil). Add the recommended 0.015 in ground vias in the plane at layout.")
    L = []; a = L.append; n = [0]
    def u(*k): n[0] += 1; return uid(name, *k, n[0])
    a(f'(footprint "{name}"\n\t(version 20241229)\n\t(generator "pcbnew")\n\t(generator_version "9.0")\n\t(layer "F.Cu")\n\t(descr "{descr}")\n\t(tags "Z-Comm MINI-14S VCO V940ME03")\n')
    for k, v, y, layer, hide in (("Reference", "REF**", -8.0, "F.SilkS", False), ("Value", name, 8.0, "F.Fab", False), ("Datasheet", "", 0, "F.Fab", True), ("Description", "", 0, "F.Fab", True)):
        a(f'\t(property "{k}" "{v}"\n\t\t(at 0 {y} 0)\n\t\t(layer "{layer}")\n' + ('\t\t(hide yes)\n' if hide else '') +
          f'\t\t(uuid "{uid(name, k)}")\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1 1)\n\t\t\t\t(thickness 0.15)\n\t\t\t)\n\t\t)\n\t)\n')
    a('\t(attr smd)\n')
    def rect(x0, y0, x1, y1, layer, w):
        a(f'\t(fp_rect\n\t\t(start {x0:.3f} {y0:.3f})\n\t\t(end {x1:.3f} {y1:.3f})\n\t\t(stroke\n\t\t\t(width {w})\n\t\t\t(type solid)\n\t\t)\n\t\t(fill no)\n\t\t(layer "{layer}")\n\t\t(uuid "{u("r", layer)}")\n\t)\n')
    rect(-6.35, -6.35, 6.35, 6.35, "F.Fab", 0.1); rect(-7.4, -7.4, 7.4, 7.4, "F.CrtYd", 0.05)
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):                           # silk corner ticks outside the castellations
        for dx, dy in ((1.2, 0), (0, 1.2)):
            a(f'\t(fp_line\n\t\t(start {sx * 7.0:.3f} {sy * 7.0:.3f})\n\t\t(end {sx * (7.0 - dx):.3f} {sy * (7.0 - dy):.3f})\n\t\t(stroke\n\t\t\t(width 0.12)\n\t\t\t(type solid)\n\t\t)\n\t\t(layer "F.SilkS")\n\t\t(uuid "{u("silk")}")\n\t)\n')
    a(f'\t(fp_circle\n\t\t(center 7.6 -7.6)\n\t\t(end 7.85 -7.6)\n\t\t(stroke\n\t\t\t(width 0.12)\n\t\t\t(type solid)\n\t\t)\n\t\t(fill yes)\n\t\t(layer "F.SilkS")\n\t\t(uuid "{u("dot")}")\n\t)\n')   # vendor top orientation dot (top right)
    def pad(num, xi, yi):
        x, y = c(xi, yi); horiz = xi in (0.0, 0.5)
        w, h = (PL, PW) if horiz else (PW, PL)
        a(f'\t(pad "{num}" smd oval\n\t\t(at {x:.3f} {y:.3f})\n\t\t(size {w:.3f} {h:.3f})\n\t\t(layers "F.Cu" "F.Mask" "F.Paste")\n\t\t(uuid "{u("p", num)}")\n\t)\n')
    for num, (xi, yi) in live.items(): pad(num, xi, yi)
    for xi, yi in gnd: pad(4, xi, yi)
    # ground plane: 0.030..0.470 in, notches around the live pads (drawing; >= 0.030 in from each live pad)
    poly = [(0.030, 0.030), (0.145, 0.030), (0.145, 0.090), (0.285, 0.090), (0.285, 0.030), (0.470, 0.030), (0.470, 0.470), (0.385, 0.470),
            (0.385, 0.415), (0.220, 0.415), (0.220, 0.470), (0.030, 0.470), (0.030, 0.380), (0.130, 0.380), (0.130, 0.250), (0.030, 0.250)]
    pts = " ".join("(xy %.3f %.3f)" % c(xi, yi) for xi, yi in poly)
    a(f'\t(pad "4" smd custom\n\t\t(at 0 0)\n\t\t(size 1 1)\n\t\t(layers "F.Cu" "F.Mask")\n\t\t(options\n\t\t\t(clearance outline)\n\t\t\t(anchor rect)\n\t\t)\n'
      f'\t\t(primitives\n\t\t\t(gr_poly\n\t\t\t\t(pts\n\t\t\t\t\t{pts}\n\t\t\t\t)\n\t\t\t\t(width 0)\n\t\t\t\t(fill yes)\n\t\t\t)\n\t\t)\n\t\t(uuid "{u("plane")}")\n\t)\n')
    for x in (-2.0, 1.0, 4.0):                                                    # paste: 3 x 3 windows of 2 mm (~1/3 of the plane), clear of the notches
        for y in (-2.5, 0.0, 2.5):
            a(f'\t(pad "" smd rect\n\t\t(at {x:.3f} {y:.3f})\n\t\t(size 2 2)\n\t\t(layers "F.Paste")\n\t\t(uuid "{u("paste")}")\n\t)\n')
    a('\t(embedded_fonts no)\n)\n')
    return "".join(L)

# Laird BMI-S two-piece shield frames (design/SHIELD_CANS.md). Recommended land pattern: 1.00 mm wide pads along the frame wall, outer pad edges
# 0.40 mm outside the frame (span = frame + 0.80), straight segments of equal length and gap centred on each side, L-shaped corner pads taking
# the rest. The catalog drawings (laird_board_level_shields_catalog.pdf, pp. 9-15) have slips (203: corners 3.57 / 3.24; 205: 3.30 / 2.70 mm
# segments, wrong: its sales sheet has 3.80 / 2.20 like the rest); the frames are symmetric, so the segments are centred here and the corners
# take the rest. Sales sheets win over the catalog (203: BMI-S-203-SALES 08/03/23; 205: BMI-S-205-SALES 05/11/12; 209: BMI-S-209-SALES 07/14/20).
# name: frame (x, y, h), pad span (x, y), segments along x (n, length, gap), along y (n, length, gap), cover (x, y) from Laird's parts CSV,
# assembled height or None, source
BMI = {
    "202": ((16.50, 16.50, 3.60), (17.30, 17.30), (1, 3.80, 2.20), (1, 3.80, 2.20), (16.96, 16.96), None, "Laird catalog p. 8 (footprint: L corners 4.55, one 3.80 segment per side; cover 16.96)"),
    "203": ((26.21, 26.21, 5.08), (27.02, 27.02), (3, 3.80, 2.20), (3, 3.80, 2.20), (26.67, 26.67), 5.21, "BMI-S-203-SALES (08/03/23)"),
    "204": ((32.00, 32.00, 6.00), (32.80, 32.80), (4, 3.80, 2.20), (4, 3.80, 2.20), (32.46, 32.46), None, "Laird catalog p. 10"),
    "205": ((38.10, 25.40, 6.00), (38.90, 26.20), (5, 3.80, 2.20), (3, 3.80, 2.20), (38.56, 25.86), 6.13, "BMI-S-205-SALES (05/11/12)"),
    "206": ((36.83, 33.68, 5.08), (37.63, 34.48), (4, 3.80, 2.20), (4, 3.80, 2.20), (37.29, 34.14), None, "Laird catalog p. 12"),
    "208": ((39.60, 39.60, 7.00), (40.40, 40.40), (5, 3.80, 2.20), (5, 3.80, 2.20), (40.20, 40.20), None, "Laird catalog p. 14"),
    "209": ((29.36, 18.50, 7.00), (30.16, 19.30), (3, 3.80, 2.20), (1, 3.80, 2.20), (29.96, 19.10), 7.20, "BMI-S-209-SALES (07/14/20), catalog p. 14 agrees"),
    "210": ((44.00, 30.50, 3.00), (44.80, 31.30), (6, 3.80, 2.20), (4, 3.80, 2.20), (44.60, 31.10), None, "Laird catalog p. 15"),
}
BMI_FLANGE, BMI_KEEP = 0.75, 0.5      # frame foot flange inside the wall (203-206 drawings); component keep-out from the foot (SHIELD_CANS.md section 3)

def laird_bmi_fp(name, key):
    (fx, fy, fh), (sx, sy), segx, segy, (cx_, cy_), hasm, src = BMI[key]
    W = 1.00
    corner = lambda span, n, s, g: (span - n * s - (n + 1) * g) / 2
    kx, ky = corner(sx, *segx), corner(sy, *segy)
    kin = (fx / 2 - BMI_FLANGE - BMI_KEEP, fy / 2 - BMI_FLANGE - BMI_KEEP)
    descr = (f"Laird BMI-S-{key}-F two-piece board-level shield frame, {fx:.2f} x {fy:.2f} x {fh:.2f} mm (cover BMI-S-{key}-C"
             + (f", {hasm:.2f} mm assembled" if hasm else "") + f"). Land pattern from {src}: {W:.2f} mm pads, outer edges {sx:.2f} x {sy:.2f} mm, "
             f"{segx[0]} x {segx[1]:.2f} mm segments / {segx[2]:.2f} mm gaps along x, {segy[0]} x {segy[1]:.2f} / {segy[2]:.2f} along y, L corners "
             f"{kx:.3f} x {ky:.3f} mm. All pads = pin 1 (GND): join them to the L1 ground ring and stitch it to L2 every 2-3 mm (design/SHIELD_CANS.md). "
             f"F.Fab: frame (solid), cover (dash) and component keep-out {BMI_KEEP} mm inside the {BMI_FLANGE} mm foot flange (dash). No courtyard: parts go inside the frame. "
             f"Pads connect solid to zones (ground ring, no thermal reliefs). Rule areas on F.Cu (no footprints; tracks, vias, pads and pour allowed) cover the band from the "
             f"outer pad edges to the component keep-out line, so DRC flags any part whose courtyard reaches under the wall, the foot or the cover skirt.")
    L = []; a = L.append; n = [0]
    def u(*k): n[0] += 1; return uid(name, *k, n[0])
    a(f'(footprint "{name}"\n\t(version 20241229)\n\t(generator "pcbnew")\n\t(generator_version "9.0")\n\t(layer "F.Cu")\n\t(descr "{descr}")\n\t(tags "Laird BMI-S shield can frame RF")\n')
    for k, v, y, hide in (("Reference", "REF**", -sy / 2 - 1.2, False), ("Value", name, sy / 2 + 1.2, False), ("Datasheet", "", 0, True), ("Description", "", 0, True)):
        a(f'\t(property "{k}" "{v}"\n\t\t(at 0 {y:.3f} 0)\n\t\t(layer "F.Fab")\n' + ('\t\t(hide yes)\n' if hide else '') +
          f'\t\t(uuid "{uid(name, k)}")\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1 1)\n\t\t\t\t(thickness 0.15)\n\t\t\t)\n\t\t)\n\t)\n')
    a('\t(attr smd allow_missing_courtyard)\n')
    def rect(hx, hy, typ):
        a(f'\t(fp_rect\n\t\t(start {-hx:.3f} {-hy:.3f})\n\t\t(end {hx:.3f} {hy:.3f})\n\t\t(stroke\n\t\t\t(width 0.1)\n\t\t\t(type {typ})\n\t\t)\n\t\t(fill no)\n\t\t(layer "F.Fab")\n\t\t(uuid "{u("r")}")\n\t)\n')
    rect(fx / 2, fy / 2, "solid"); rect(cx_ / 2, cy_ / 2, "dash"); rect(*kin, "dash")
    pad = lambda x, y, w, h: a(f'\t(pad "1" smd rect\n\t\t(at {x:.4f} {y:.4f})\n\t\t(size {w:.4f} {h:.4f})\n\t\t(layers "F.Cu" "F.Mask" "F.Paste")\n\t\t(zone_connect 2)\n\t\t(uuid "{u("p", x, y)}")\n\t)\n')
    hx, hy = sx / 2 - W / 2, sy / 2 - W / 2                         # pad centre lines
    for (n_, s, g), along_x in ((segx, True), (segy, False)):
        for i in range(n_):
            c = (i - (n_ - 1) / 2) * (s + g)
            for side in (-1, 1):
                if along_x: pad(c, side * hy, s, W)
                else: pad(side * hx, c, W, s)
    for ex in (-1, 1):                                              # L corners: custom pad anchored in the corner square, legs kx along x and ky along y
        for ey in (-1, 1):
            x0, y0 = ex * hx, ey * hy
            ax, ay = -ex, -ey                                       # legs point towards the middle of each side
            h = W / 2
            pts = [(ex * h, ey * h), (ax * (kx - h), ey * h), (ax * (kx - h), ay * h), (-ex * h, ay * h), (-ex * h, ay * (ky - h)), (ex * h, ay * (ky - h))]
            pp = " ".join(f"(xy {x:.4f} {y:.4f})" for x, y in pts)
            a(f'\t(pad "1" smd custom\n\t\t(at {x0:.4f} {y0:.4f})\n\t\t(size {W:.4f} {W:.4f})\n\t\t(layers "F.Cu" "F.Mask" "F.Paste")\n\t\t(zone_connect 2)\n\t\t(options\n\t\t\t(clearance outline)\n\t\t\t(anchor rect)\n\t\t)\n'
              f'\t\t(primitives\n\t\t\t(gr_poly\n\t\t\t\t(pts\n\t\t\t\t\t{pp}\n\t\t\t\t)\n\t\t\t\t(width 0)\n\t\t\t\t(fill yes)\n\t\t\t)\n\t\t)\n\t\t(uuid "{u("c", ex, ey)}")\n\t)\n')
    ox, oy = sx / 2, sy / 2                                         # keep-out band: outer pad edges -> component keep-out line
    for side, (x0, y0, x1, y1) in (("top", (-ox, -oy, ox, -kin[1])), ("bottom", (-ox, kin[1], ox, oy)),
                                   ("left", (-ox, -kin[1], -kin[0], kin[1])), ("right", (kin[0], -kin[1], ox, kin[1]))):
        a(f'\t(zone\n\t\t(net 0)\n\t\t(net_name "")\n\t\t(layer "F.Cu")\n\t\t(uuid "{u("ko", side)}")\n\t\t(name "Shield frame keep-out {side}")\n\t\t(hatch edge 0.5)\n'
          '\t\t(connect_pads\n\t\t\t(clearance 0)\n\t\t)\n\t\t(min_thickness 0.25)\n\t\t(filled_areas_thickness no)\n'
          '\t\t(keepout\n\t\t\t(tracks allowed)\n\t\t\t(vias allowed)\n\t\t\t(pads allowed)\n\t\t\t(copperpour allowed)\n\t\t\t(footprints not_allowed)\n\t\t)\n'
          '\t\t(placement\n\t\t\t(enabled no)\n\t\t\t(sheetname "")\n\t\t)\n\t\t(fill\n\t\t\t(thermal_gap 0.5)\n\t\t\t(thermal_bridge_width 0.5)\n\t\t)\n'
          f'\t\t(polygon\n\t\t\t(pts\n\t\t\t\t(xy {x0:.4f} {y0:.4f}) (xy {x1:.4f} {y0:.4f}) (xy {x1:.4f} {y1:.4f}) (xy {x0:.4f} {y1:.4f})\n\t\t\t)\n\t\t)\n\t)\n')
    a('\t(embedded_fonts no)\n)\n')
    return "".join(L)

# Footprints edited by hand in the KiCad footprint editor: write_footprints() never overwrites an existing file of these.
HAND_OWNED_FOOTPRINTS = {"ZComm_MINI-14S-L"}     # owner, 2026-11-08: matched to the datasheet recommended PCB layout (zcomm_mini14s_fp = first draft)

# Hand-soldering variant of KiCad's Inductor_SMD:L_7.3x7.3_H4.5 for the mini-carrier SRI0704 / SPI0705 inductors (owner 2026-12-11):
# pads 2.0 (along the axis, stock 1.5) x 2.5 mm (across, stock 2.2), gap 4.7 mm (stock 4.9), so centres at +-3.35 and outer span 8.7 mm.
# Datasheet land for the SRI0704 is L 7.8 / G 4.8 / H 2.2 mm (coremaster_sri0704-220m.pdf); the larger pads are for the soldering iron.
FOOTPRINTS["L_7.3x7.3_H4.5_HandSolder"] = dict(
    descr="Inductor 7.3 x 7.3 mm, H 4.5 mm (Core Master SRI0704 / SPI0705), hand-soldering pads 2.0 x 2.5 mm, gap 4.7 mm, span 8.7 mm (stock KiCad L_7.3x7.3_H4.5: 1.5 x 2.2, gap 4.9)",
    pads=[(1, -3.35, 0, 2.0, 2.5, "pad"), (2, 3.35, 0, 2.0, 2.5, "pad")], body=(7.3, 7.3), court=(9.2, 7.8),
    tags="inductor SRI0704 SPI0705 hand soldering", model=("${KICAD10_3DMODEL_DIR}/Inductor_SMD.3dshapes/L_7.3x7.3_H4.5.step", "0 0 0"))

FOOTPRINTS["R_Array_Concave_4x0603_HandSolder"] = dict(
    descr="Resistor array 4 x 0603 concave, 3.2 x 1.6 mm, pitch 0.8 (UNI-OHM 4D03 / RA1206), hand-soldering pads 1.2 x 0.4 mm: stock KiCad R_Array_Concave_4x0603 (0.9 x 0.4 at +-0.85) with the outer pad edge 0.3 mm further out",
    pads=[(n, -1.0 if n <= 4 else 1.0, (-1.2 + 0.8 * (n - 1)) if n <= 4 else (1.2 - 0.8 * (n - 5)), 1.2, 0.4, "pad") for n in range(1, 9)],
    body=(1.6, 3.2), court=(3.7, 3.75), silk=(0.4, 1.72), pin1=(-1.0, -1.75),
    tags="resistor array 4D03 RA1206 hand soldering", model=("${KICAD10_3DMODEL_DIR}/Resistor_SMD.3dshapes/R_Array_Concave_4x0603.step", "0 0 0"))

# Own footprints from the manufacturers' drawings, replacing the verbatim SamacSys copies of import_te_sodimm.py (2026-12-18, public release:
# vendor library files may not be redistributed). Origins and pad numbers are those of the copies, so the placed carrier parts keep their
# positions and nets; pads were checked identical to the copies (compare old/new pads, carrier Gerber diff). 3D models stay private (lib/3d).
def _te_sodimm():
    pads = []
    for n in range(1, 201):                                  # odd row y -9.825, even row y -1.625; key gap 4.2 between pins 39/41 and 40/42
        odd = n % 2
        k = (n - 1) // 2 if odd else (n - 2) // 2            # position in its row
        x0 = 31.65 if odd else 31.35
        x = x0 - 0.6 * k - (4.2 - 0.6 if k >= 20 else 0)
        pads.append((n, round(x, 3), -9.825 if odd else -1.625, 0.35, 2.0, "rect"))
    pads += [("MP1", 32.55, 6.275, 4.5, 4.6, "rect"), ("MP2", -32.55, 6.275, 4.5, 4.6, "rect"),
             ("MH1", 33.4, -5.725, 1.6, 0, "npth"), ("MH2", -33.4, -5.725, 1.1, 0, "npth")]
    return pads
FOOTPRINTS["TE_1473149-4_SODIMM200"] = dict(
    descr="TE 1473149-4 DDR2 SO-DIMM 200-pin socket, 1.8 V key, standard profile. Pads from TE customer drawing C-1473149 rev K3, sheet 2 (reference PCB pattern layout, connector mounting side): "
          "pads 0.35 x 2.0 at 0.6 pitch per row, rows 8.2 apart (inner pad edges 3.1 from the hole line), pin 1 1.75 from the 1.6 mm hole, key gap 4.2 between pins 39/41 and 40/42 "
          "(key line 2.7 past pin 39 = D3, 2.4 past pin 40 = D4, 1.8 V), hold-down pads MP1/MP2 4.5 x 4.6 centred 12.0 from the hole line with inner edges 30.3 from the centre (tie to GND), "
          "NPTH locating holes MH1 1.6 / MH2 1.1 on the hole line, 66.8 apart. Odd pins on the outer row (y -9.825), even on the inner row (y -1.625). Origin: connector centre, 5.725 from the hole line "
          "towards the hold-downs. Body 71.1 x 21.45 (sheet 1). 3D model lib/3d/1473149-4.stp (vendor, not redistributed)",
    pads=_te_sodimm(), body=(71.1, 21.45), court=(73.1, 23.45), silk_box=(72.4, 22.8), tags="TE 1473149-4 SODIMM DDR2 socket 200 pin", pin1=(31.65, -11.3),
    model=("${KIPRJMOD}/../../private/hw/lib/3d/1473149-4.stp", "-90 0 0", "0 2.0 3.19"))

def _rjmg():
    pads = [("P1", 0.0, 0.0, 0.89, 1.446, "tht_rect")]
    pads += [(f"P{n}", round(-1.27 * (n - 1), 3), 0.0 if n % 2 else -2.54, 0.89, 1.446, "tht") for n in range(2, 11)]
    pads += [("L1", -12.5, 10.92, 1.02, 1.53, "tht"), ("L2", -12.5, 8.89, 1.02, 1.53, "tht"), ("L3", 1.07, 10.92, 1.02, 1.53, "tht"), ("L4", 1.07, 8.89, 1.02, 1.53, "tht"),
             ("MH1", 2.03, 3.3, 1.6, 2.4, "tht"), ("MH2", -13.46, 3.3, 1.6, 2.4, "tht"), ("MH3", 0.0, 6.35, 3.25, 0, "npth"), ("MH4", -11.43, 6.35, 3.25, 0, "npth")]
    return pads
FOOTPRINTS["Amphenol_RJMG201K21120FR"] = dict(
    descr="Amphenol RJMG201K21120FR RJ45 magjack (RJMG21X series, 1000BASE-T, top entry, single port with filter). Holes from Amphenol customer drawing RJMG201K2XX20XR rev AX2, sheet 1 "
          "(recommended PCB layout, component side view): P1-P10 dia 0.89 in two rows 2.54 apart at 1.27 stagger (P1 square), shield tabs MH1/MH2 dia 1.60 15.49 apart, 3.05 above the peg line, "
          "NPTH pegs MH3/MH4 dia 3.25 11.43 apart, P1 row 6.35 above the peg line, LEDs L1-L4 dia 1.02 (L2/L4 2.54, L1/L3 4.57 below the peg line, 13.57 apart, 1.07 outside the peg columns). "
          "Copper diameters (not in the drawing): 1.446 signal, 1.53 LED, 2.4 shield. Housing 15.75 x 21.65, front edge 10.84 below the peg line. Origin P1. "
          "3D model lib/3d/RJMG201K21120FR.stp (vendor, not redistributed)",
    pads=_rjmg(), body=(15.75, 21.65), court=(19.89, 23.65), center=(-5.715, 6.365), attr="through_hole", tags="Amphenol RJMG201K21120FR RJ45 magjack",
    pin1=(1.2, -0.9), model=("${KIPRJMOD}/../../private/hw/lib/3d/RJMG201K21120FR.stp", "-90 0 -90", "-11.64 -16.99 -0.12"))

FOOTPRINTS["Coilcraft_XGL4030-222MEC"] = dict(
    descr="Coilcraft XGL4030 shielded power inductor, 4.0 x 4.0 x 3.1 mm. Recommended land pattern from Coilcraft Document 1575-4 (rev 02/19/26): pads 0.98 x 3.4, 2.37 centre to centre. "
          "3D model lib/3d/XGL4030-222MEC.stp (vendor, not redistributed)",
    pads=[(1, -1.185, 0, 0.98, 3.4, "rect"), (2, 1.185, 0, 0.98, 3.4, "rect")], body=(4.0, 4.0), court=(6.0, 6.0),
    tags="Coilcraft XGL4030 inductor", model=("${KIPRJMOD}/../../private/hw/lib/3d/XGL4030-222MEC.stp", "0 0 0"))

FOOTPRINTS["ADI_AD9508BCPZ_LFCSP-24"] = dict(
    descr="ADI LFCSP-24 4 x 4 mm, 0.5 mm pitch (CP-24-14, AD9508 datasheet Rev. G, Figure 61; JEDEC MO-220-WGGD-8). ADI gives no land pattern: pads 0.30 x 0.85 at +-1.95 "
          "(outer span 4.75), exposed pad 2.44 sq, the geometry of the carrier as built (owner, 2026-12-18; first from the vendor's IPC-7351 calculation): pad width = lead width b max 0.30, "
          "exposed pad = EP max 2.44, pads reach 0.375 beyond the nominal body edge and 0.075 inside the shortest lead end (body 4.00, L 0.30-0.50). EP = VSS. "
          "3D model lib/3d/AD9508BCPZ.stp (vendor, not redistributed)",
    pads=[(n, x, y, w, h, "rect" if k == "pad" else k) for n, x, y, w, h, k in qfn_ring(6, 0.5, 0.30, 0.85, 4.75, 2.44)], body=(4.0, 4.0), court=(5.25, 5.25), silk_box=(5.1, 5.1),
    tags="ADI LFCSP-24 CP-24-14 AD9508", pin1=(-2.8, -1.25), model=("${KIPRJMOD}/../../private/hw/lib/3d/AD9508BCPZ.stp", "0 0 0"))

def write_footprints():
    d = f"{HW}/lib/radar.pretty"
    os.makedirs(d, exist_ok=True)
    for k, v in FOOTPRINTS.items():
        open(f"{d}/{k}.kicad_mod", "w").write(fp_text(k, v["descr"], v["pads"], v["body"], v["court"], v["tags"], v.get("pin1"), attr=v.get("attr", "smd"),
                                                      model=v.get("model"), silk=v.get("silk"), center=v.get("center"), silk_box=v.get("silk_box")))
    open(f"{d}/Wilkinson_5G8_Ring_JLC7628.kicad_mod", "w").write(wilkinson_fp("Wilkinson_5G8_Ring_JLC7628"))
    for name, fn in (("ZComm_MINI-14S-L", zcomm_mini14s_fp),):
        if name in HAND_OWNED_FOOTPRINTS and os.path.exists(f"{d}/{name}.kicad_mod"): print(f"  hand-owned footprint kept: {name}"); continue
        open(f"{d}/{name}.kicad_mod", "w").write(fn(name))
    for key in BMI:
        open(f"{d}/Laird_BMI-S-{key}-F.kicad_mod", "w").write(laird_bmi_fp(f"Laird_BMI-S-{key}-F", key))

if __name__ == "__main__":
    write_symbols(); write_footprints()
    print(len(PARTS), "symbols,", len(FOOTPRINTS) + 2 + len(BMI), "footprints")
