"""RF mezzanine rev 0.2: PMA3 → JSW2 ─[PMA3 | bypass]─ JSW2 → (BFCN opt.) → MCA1-80LH+ passive mixer (MCA1-60LH+ until 2026-11-20) → OPA1611 IF preamp."""
import math
db = lambda x: 10*math.log10(x); lin = lambda d: 10**(d/10)
INP  = (-0.3, 0.3)
LNA  = (20.7, 1.56)      # PMA3-83LN+ @5.5–6 GHz, 5 V
SW   = (-0.57, 0.57)     # JSW2-63DR+ @5–6 GHz (typ)
THRU = (-0.3, 0.3)       # bypass line
BPF  = (-1.85, 1.85)     # BFCN-5750+
MIX  = (-7.1, 7.1)       # MCA1-80LH+ (6.37 dB CL @5.8 GHz datasheet; +0.7 dB margin for LO ~+10 dBm). Was MCA1-60LH+ (5.76 dB @5.7 GHz) -> (-6.5, 6.5) until 2026-11-20
def cascade(st):
    F, G = 1.0, 1.0
    for g, nf in st:
        F += (lin(nf)-1)/G; G *= lin(g)
    return db(F), db(G)
pre_amp_en = 1.3e-9   # OPA1611 (1.1 nV/rtHz) + 10/90 ohm gain network, single-ended (~1.3 nV/rtHz, rough)
for name, st, bpf in (("LNA2 in path", [INP, LNA, SW, LNA, SW], False), ("LNA2 bypassed", [INP, LNA, SW, THRU, SW], False),
                      ("LNA2 in + BFCN", [INP, LNA, SW, LNA, SW, BPF], True), ("bypassed + BFCN", [INP, LNA, SW, THRU, SW, BPF], True)):
    nf, g = cascade(st + [MIX])
    pre = sum(s[0] for s in st)
    v_if = math.sqrt(lin(-174 + nf + g)/1000*50)        # V/rtHz at the mixer IF (50 Ω SE)
    deg = db(1 + (pre_amp_en/v_if)**2)
    print(f"{name:16s} NF {nf:4.2f} dB (+{deg:.2f} dB from IF preamp) | RF gain {g:5.1f} dB | IF noise {v_if*1e9:4.1f} nV/rtHz SE | "
          f"Tx leak @mixer {-41+pre:+5.1f} dBm | −20 dBm WiFi @mixer {-20+pre:+5.1f} dBm")
print("Loop around LNA2 via the switches (RF1↔RF2 isolation 22 dB typ ×2): loop gain ≈", round(20.7 - 44, 1), "dB → stable")
print("LO: ~+12 dBm from the LO board → ~+11 dBm at the MCA1-80LH+ (level 10, +10 dBm)")
