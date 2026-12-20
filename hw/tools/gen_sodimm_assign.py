#!/usr/bin/env python3
"""Carrier SODIMM pin assignment: validated against design/I9_SODIMM_MAP.md, writes design/I9_SODIMM_ASSIGN.md.
Run: python3 -I hw/tools/gen_sodimm_assign.py"""
import re, sys, pathlib
root = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from i9data import load_map
rows = load_map()

A = {}   # pin -> (net, note)
def put(pin, net, note=''):
    assert pin in rows, pin
    assert pin not in A, (pin, net, A.get(pin))
    A[pin] = (net, note)
def pair(p, n, net, note='', inverted=False):
    """p, n = SODIMM pins wired to the source's P and N. LVDS inputs need the P on the true (A/C) ball; inverted=True wires the
    pair the other way round on purpose (no crossover in the layout), and the gateware inverts the lane."""
    r = rows[p]; q = rows[n]
    assert r['partner'] == n and q['partner'] == p, (p, n)
    assert r['bank'] in (2, 3, 6, 7) and r['bank'] == q['bank'], (p, n)     # differential inputs: left/right banks only
    t, c = (n, p) if inverted else (p, n)
    assert rows[t]['pio'] in 'AC' and rows[c]['pio'] in 'BD', (p, n, inverted)
    if inverted: note += '; **inverted** (source P on the complement ball, invert in gateware)'
    put(p, net + '_P', note); put(n, net + '_N', note)

# Option A (owner decision 2026-10-24, design/CARRIER_DESIGN_INPUT.md rev 0.4.26): AFE LVDS on the even SODIMM row (pins 80-150, the
# side facing the AFE), all on F.Cu, in the order the bundle leaves the AFE (D1 at the top = highest pin ... D8 at the bottom; N on the
# lower pin of each pair). DCLK on the only dedicated clock pair with both pins even (PCLKT7_1, 134/132, TN-02035 5.12.4: DDR clocks may
# not come from general routing); D4 sits below DCLK and hops over it on B.Cu. Lanes span banks 2, 6, 7: 1x gearing on the primary clock.
lanes = [('D1', 150, 148, True), ('D2', 144, 142, True), ('D3', 140, 136, False), ('DCLK', 134, 132, False), ('D4', 124, 120, False),
         ('FCLK', 112, 110, False), ('D5', 104, 102, False), ('D6', 96, 92, False), ('D7', 88, 86, True), ('D8', 84, 80, False)]
for name, p, n, inv in lanes:
    note = {'DCLK': 'PCLKT7_1 (DCLK, 150 MHz DDR)', 'FCLK': 'FCLK 25 MHz (sampled as data)'}.get(name, 'AFE LVDS data')
    pair(p, n, 'AFE_' + name, note, inv)
pair(89, 85, 'SYSCLK25', 'PCLKT2_0, 25 MHz LVDS from AD9508 (odd row, faces the clock chip)')

# AFE control: leaves the AFE above D1; 3 on F.Cu to the even pins above the lanes, 3 through vias between the rows
for pin, net, note in [(156, 'AFE_PDN', 'out'), (154, 'AFE_RESET', 'out, active high'), (152, 'AFE_SCLK', 'out'),
                       (153, 'AFE_SDATA', 'out, via'), (146, 'AFE_SEN', 'out, via (between LVDS pairs D1/D2)'),
                       (130, 'AFE_SDOUT', 'in, via SN74LV1T34 (rev 0.4.13); via (between LVDS pairs DCLK/D4)'),
                       (91, 'AD9508_SYNC_N', 'open-drain out (odd row, outer side)')]:
    put(pin, net, note)

# Slot RMI signals (15 each); J1 RF1 bank 3/6, J2 RF2 banks 0/1/7, J3 LO bank 7/6 (slots numbered left to right, renumbered 2026-10-22)
sig = [('SPI_SCLK', 'out'), ('SPI_MOSI', 'out'), ('SPI_MISO', 'in'), ('SPI_CS0_N', 'out'), ('SPI_CS1_N', 'out'),
       ('GPIO0', 'io'), ('GPIO1', 'io'), ('GPIO2', 'io'), ('GPIO3', 'io'), ('GPIO4', 'io'), ('GPIO5', 'io'),
       ('I2C_SCL', 'od'), ('I2C_SDA', 'od'), ('PGOOD', 'in'), ('PRSNT_N', 'in')]
# Pins listed in the order of `sig`. J1 (owner, 2026-10-31, to remove crossings): the header end nearest the FPGA (PGOOD, PRSNT_N,
# I2C, GPIO5-1) on F.Cu straight to the low even pins, GPIO0 and SPI through vias to the low odd pins. J2: B.Cu to the via strip between the rows (even pins between the LVDS pairs and bank-2/upper odd pins),
# order set by the owner 2026-10-31 (SCLK/MOSI/MISO on 98/90/109, confirmed 2026-11-01). J3: F.Cu from the right onto the outer side of the top odd pins, top to bottom in the order of
# its series resistors (CS0 at the top).
slots = {
 'J1': [69, 67, 65, 61, 63, 71, 54, 58, 60, 64, 70, 74, 72, 78, 76],
 'J2': [98, 90, 109, 103, 101, 128, 126, 118, 116, 100, 111, 115, 113, 119, 117],
 'J3': [141, 143, 145, 149, 147, 139, 137, 135, 133, 131, 129, 125, 127, 121, 123],
}
for s, pins in slots.items():
    for pin, (n, d) in zip(pins, sig):
        put(pin, f'{s}_{n}', d)

for pin, net, note in [(57, 'SYNC_TPS', '2.000 MHz out via 74LVC1G07 (TPS62913 EN/SYNC); via'), (59, 'SYNC_6V5', '2.000 MHz out (LM53603 SYNC); via'),
                       (49, 'PG_ALL', 'in; via'), (95, 'BTN_RESET_N', 'in, 1 k series; via'), (83, 'UART_RX', 'in, from FT2232H BDBUS0 (TXD) via R70 (schematic fixed 2026-10-15)'),
                       (87, 'LED_USR0', 'out; via (inside the SYSCLK25 pair: inner side only)'), (93, 'LED_USR1', 'out; via'),
                       (97, 'TRIG_IN', 'in, reserved: future multi-carrier trigger, no connector; via'),
                       (99, 'TRIG_OUT', 'out, reserved (as TRIG_IN); via'), (81, 'UART_TX', 'out to FT2232H BDBUS1 (RXD) via R71'),
                       (79, 'ETH1_LED0', 'out, magjack 1 LED (MDIO link state)'), (77, 'ETH1_LED1', 'out'),
                       (75, 'ETH2_LED0', 'out, magjack 2 (DNP)'), (73, 'ETH2_LED1', 'out'),
                       (151, 'AD9508_RESET_N', 'out, 1 k series (R400) to the AD9508 RESET, 4.7 k pull-up R964 (rev 0.4.34); PCLKC7_0 used as I/O; no test pad (TP101 removed, TP95 on the AD9508 side)')]:
    put(pin, net, note)

# reserved / spare
# own net and test pad each (never one shared placeholder net: '(reserved)' joined all four on the carrier sheet)
RES = {155: ('SPARE_CLK_P', 'PCLKT7_0, test pad TP102'),
       51: ('SPARE_GPLL_P', 'GPLL0T, test pad TP99'), 114: ('SPARE_GPLL_N', 'GPLL0C, test pad TP100')}
AVOID = {82: 'inside LVDS pair D8 (84/80)', 94: 'inside LVDS pair D6 (96/92)', 122: 'inside LVDS pair D4 (124/120)', 138: 'inside LVDS pair D3 (140/136)',
         62: 'SN/CSN (config)', 66: 'WRITEN (config)', 68: 'DOUT/CSON (config)',
         42: 'D7 (config/quad SPI)', 44: 'D6', 46: 'D5', 48: 'D2', 50: 'D3', 52: 'D4', 41: 'module LED D2 (L2)'}
for k in list(RES): assert k in rows and k not in A
for k in AVOID: assert k in rows and k not in A

used = set(A) | set(RES)
spare = sorted(set(rows) - used - set(AVOID))
out = ['# Carrier SODIMM pin assignment (option A, 2026-10-24)', '',
       'Generated by `hw/tools/gen_sodimm_assign.py` (validated against `I9_SODIMM_MAP.md`: pin exists, LVDS pairs on one left/right bank, P on the true A/C ball unless marked inverted). **Bank VCCIO 3.3 V (decision 2026-10-13; open-source i5/i9 carriers with 3.3 V I/O work; confirm by measurement at first power-up).** Placement and routing plan: `CARRIER_DESIGN_INPUT.md` §9a and §9c, diagram `diagrams/routing_A.png`.', '',
       '## Rules applied',
       '- The SODIMM socket lies along y right of the board centre; its **even row** (x 141.6) faces the module, the AFE, J1, J2 and the power area, its **odd row** (x 149.8) faces J3, the clocks, USB and Ethernet. F.Cu cannot pass between the 0.6 mm-pitch pads: inner-side signals reach odd pins (and the even pins between LVDS pairs) through vias in the strip between the rows.',
       '- **AFE LVDS on even pins 80–150, all F.Cu**, in the bundle order D1 (top, highest pin) … D8, N on the lower pin. DCLK on PCLKT7_1 (134/132), the only dedicated clock pair with both pins even (TN-02035 §5.12.4: DDR clocks may not come from general routing); D4 (124/120) hops over DCLK on B.Cu. FCLK is sampled as data. Lanes span banks 2, 6 and 7: 1x gearing (IDDRX1F on the primary clock) allows that (TN-02035 §5.12.4), 300 Mb/s against a 500 Mb/s limit (DS Table 3.22). **D1, D2 and D7 are wired inverted** (source P on the complement ball, no crossover): invert in gateware.',
       '- Pins inside an LVDS pair (82, 94, 122, 138) are not used; pins between pairs carry slow signals through the via strip.',
       '- **SYSCLK25 on PCLKT2_0 (89/85)**, odd row, so the AD9508 output does not cross the socket.',
       '- J1 (RF1) on F.Cu below the AFE: PGOOD, PRSNT_N, I2C and GPIO5–1 on the low even pins (78 down to 54), GPIO0 and SPI through vias to the low odd pins (71 down to 61) (owner, 2026-10-31). J2 (RF2) on B.Cu to the via strip, order set by the owner 2026-10-31 (SCLK 98, MOSI 90, MISO 109, confirmed 2026-11-01). J3 (LO) on F.Cu from the right to the top odd pins. Right-hand side top to bottom: J3, AD9508 SYNC, SYSCLK25, UART, Ethernet LEDs.',
       '- Avoided: bank 8 configuration pins (SN/CSN, WRITEN, DOUT/CSON, D2–D7: shared with the module flash/boot) and pin 41 (module LED D2, ball L2). **No spare pins**: every usable pin is assigned or reserved (the three remaining spare clock pins, each on its own test pad, are the only slack; pin 151 became the AD9508 RESET in rev 0.4.34).',
       '- VREF-capable pins are used as normal I/O (no referenced I/O standard on the carrier).', '',
       '## Assignment', '', '| SODIMM | Ball | Bank | Net | Note |', '|---|---|---|---|---|']
for pin in sorted(A):
    r = rows[pin]; out.append(f"| {pin} | {r['ball']} | {r['bank']} | {A[pin][0]} | {A[pin][1]} |")
for pin in sorted(RES):
    r = rows[pin]; out.append(f"| {pin} | {r['ball']} | {r['bank']} | {RES[pin][0]} | spare clock input ({RES[pin][1]}) |")
cnt = {}
for pin in A: cnt[rows[pin]['bank']] = cnt.get(rows[pin]['bank'], 0) + 1
out += ['', '## Summary', f"- Assigned: **{len(A)}** pins ({len(A)-sum(1 for n,_ in A.values() if n.startswith('AFE_D') or n.startswith('AFE_DCLK') or n.startswith('AFE_FCLK') or n.startswith('SYSCLK'))} single-ended + {sum(1 for n,_ in A.values() if n.startswith('AFE_D') or n.startswith('AFE_DCLK') or n.startswith('AFE_FCLK') or n.startswith('SYSCLK'))} LVDS), spare clock pins on test pads: {len(RES)}, avoided: {len(AVOID)}, spare: **{len(spare)}**.",
        '- Per bank: ' + ', '.join(f'bank {b}: {c}' for b, c in sorted(cnt.items())),
        '- Spare pins: ' + ', '.join(f"{p} ({rows[p]['ball']}, b{rows[p]['bank']})" for p in spare),
        '- Avoided: ' + ', '.join(f"{p} {n}" for p, n in sorted(AVOID.items())),
        '', '## Checks to do at layout', '- Ball ↔ function against the Lattice pinout CSV (the map comes from prjtrellis).',
        '- Bank VCCIO 3.3 V, measured 2026-12-18 (`CARRIER_BRINGUP.md` step −1); the LVDS inputs do not depend on it.',
        '- Single-ended outputs between LVDS pairs (J2 SPI, AFE control) and the 2 MHz SYNC outputs: slow slew, 4 mA.',
        '- Capture: GDDRX1 centred mode (`CARRIER_DESIGN_INPUT.md` §6: DCLK centred in the eye), IDDRX1F clocked from the PCLK pin, no DLLDELD; per-lane DELAYF (~25 ps steps, TN-02035) absorbs the skew between banks 2, 6 and 7 and the D4 hop.']
(root/'design/I9_SODIMM_ASSIGN.md').write_text('\n'.join(out) + '\n')
print(len(A), 'assigned;', len(spare), 'spare:', spare)
