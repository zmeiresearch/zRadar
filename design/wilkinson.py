"""Wilkinson splitters W0/W2 on the LO card: arm geometry and a circuit check (2026-11-07).
Stack-up JLC04161H-7628: L1 over L2, prepreg 0.2104 mm, er 4.4 (JLC), 1 oz outer copper (35 um), solder mask on top.
Arm width from JLC's impedance calculator (design/impedance/jlc_impedance_7628_mezz.*): 70.7 ohm microstrip = 0.164 mm.
Closed-form models (Hammerstad-Jensen with thickness correction, Kirschning-Jansen dispersion) give eeff; the solder mask is
taken into account by calibrating eeff so that the model reproduces JLC's 70.7 ohm at 0.164 mm (Z ~ 1/sqrt(eeff) for a fixed
geometry). Lengths are ESTIMATES until an EM check (openEMS) or a coupon: the circuit sweep below shows how little they matter.
Run: python3 design/wilkinson.py
Superseded for the arm length by design/openems/ (2026-11-07: 7.15 mm). This script's mask calibration puts the whole JLC-vs-model
impedance difference on the mask, but most of it is the 35 um copper, which LOWERS eeff: its 7.0 mm is about 2 % short. The circuit
sweep (sensitivity to length, impedance and resistor inductance) stays valid."""
import math
import numpy as np

C0 = 299.792458          # mm * GHz
H, ER, T = 0.2104, 4.4, 0.035
F0, BAND = 5.8, (5.725, 5.875)
Z_ARM, W_ARM = 70.71, 0.164
R_ISO = 100.0

def hj(w, h=H, er=ER, t=T):
    """Hammerstad-Jensen microstrip: (Z0, eeff static), with the thickness correction."""
    if t > 0:
        dw1 = t / math.pi * math.log(1 + 4 * math.e / (t / h * (1 / math.tanh(math.sqrt(6.517 * w / h))) ** 2))
        dwr = 0.5 * (1 + 1 / math.cosh(math.sqrt(er - 1))) * dw1
        w = w + dwr
    u = w / h
    a = 1 + math.log((u**4 + (u / 52) ** 2) / (u**4 + 0.432)) / 49 + math.log(1 + (u / 18.1) ** 3) / 18.7
    b = 0.564 * ((er - 0.9) / (er + 3)) ** 0.053
    ee = (er + 1) / 2 + (er - 1) / 2 * (1 + 10 / u) ** (-a * b)
    fu = 6 + (2 * math.pi - 6) * math.exp(-((30.666 / u) ** 0.7528))
    z01 = 60 * math.log(fu / u + math.sqrt(1 + (2 / u) ** 2))
    return z01 / math.sqrt(ee), ee

def kj(ee0, w, f, h=H, er=ER):
    """Kirschning-Jansen dispersion of eeff (f in GHz, lengths in mm)."""
    u, fn = w / h, f * h                                     # fn in GHz*mm
    p1 = 0.27488 + (0.6315 + 0.525 / (1 + 0.0157 * fn) ** 20) * u - 0.065683 * math.exp(-8.7513 * u)
    p2 = 0.33622 * (1 - math.exp(-0.03442 * er))
    p3 = 0.0363 * math.exp(-4.6 * u) * (1 - math.exp(-((fn / 38.7) ** 4.97)))
    p4 = 1 + 2.751 * (1 - math.exp(-((er / 15.916) ** 8)))
    p = p1 * p2 * ((0.1844 + p3 * p4) * fn) ** 1.5763
    return er - (er - ee0) / (1 + p)

def eeff(w, f, mask_k):
    z, e0 = hj(w)
    return kj(e0 * mask_k, w, f)

def s3(f, theta_scale, eef, z_arm=Z_ARM, r=R_ISO, l_ind=0.0, imbalance=0.0):
    """S-matrix of an ideal-line Wilkinson (port 1 = input, 2/3 = outputs, Z0 = 50) by nodal analysis.
    theta_scale: arm electrical length / 90 deg at F0; imbalance: relative length difference of arm 3."""
    zr = r + 2j * math.pi * f * l_ind                      # f in GHz, l_ind in nH: GHz * nH = ohm / (2 pi)
    def yline(theta):
        return np.array([[-1j / math.tan(theta), 1j / math.sin(theta)], [1j / math.sin(theta), -1j / math.tan(theta)]]) / z_arm
    th = math.pi / 2 * theta_scale * f / F0 * math.sqrt(eef(f) / eef(F0))
    Y = np.zeros((3, 3), complex)
    for k, scale in ((1, 1.0), (2, 1.0 + imbalance)):
        y = yline(th * scale)
        idx = (0, k)
        for i in range(2):
            for j in range(2): Y[idx[i], idx[j]] += y[i, j]
    yr = 1 / zr
    Y[1, 1] += yr; Y[2, 2] += yr; Y[1, 2] -= yr; Y[2, 1] -= yr
    I = np.eye(3); z0 = 50.0
    return (I - z0 * Y) @ np.linalg.inv(I + z0 * Y)

def db(x): return 20 * math.log10(abs(x))

if __name__ == "__main__":
    z_model, e_static = hj(W_ARM)
    mask_k = (z_model / Z_ARM) ** 2                      # calibrate to JLC's 70.7 ohm (includes the solder mask)
    e_f0 = eeff(W_ARM, F0, mask_k)
    lam_g = C0 / F0 / math.sqrt(e_f0)
    L = lam_g / 4
    print(f"70.7 ohm arm, w = {W_ARM} mm: model Z (no mask) {z_model:.1f} ohm, eeff static {e_static:.3f}; mask factor {mask_k:.3f} (calibrated to JLC)")
    print(f"eeff at {F0} GHz incl. mask and dispersion: {e_f0:.3f}  ->  lambda_g {lam_g:.2f} mm, quarter-wave arm L = {L:.2f} mm (centreline)")
    w50 = 0.358
    z50, e50 = hj(w50); e50f = kj(e50 * (z50 / 50.0) ** 2, w50, F0)
    print(f"50 ohm microstrip check, w = {w50}: model Z (no mask) {z50:.1f} ohm, eeff at {F0} GHz {e50f:.3f} (lambda_g/4 {C0 / F0 / math.sqrt(e50f) / 4:.2f} mm)")
    # ring layout: two semicircular arms meeting at the isolation resistor; resistor pad centres 1.0 mm apart (0402)
    gap = 1.0
    d_ring = (2 * L + gap) / math.pi
    print(f"Ring layout: centreline diameter {d_ring:.2f} mm (circumference 2L + {gap} mm resistor gap); arms {d_ring - W_ARM:.2f} mm apart edge to edge across the ring")
    ef = lambda f: eeff(W_ARM, f, mask_k)
    print("\nCircuit check (ideal lines, junction and bends ignored), worst value over 5.725-5.875 GHz:")
    print(f"{'case':44s} {'S11':>7s} {'S21':>7s} {'S22':>7s} {'S23 iso':>8s}  (dB)")
    cases = [("nominal", dict()), ("arms 5 % long", dict(theta_scale=1.05)), ("arms 5 % short", dict(theta_scale=0.95)),
             ("arms 10 % long", dict(theta_scale=1.10)), ("arm impedance 75 ohm (track 10 % narrow)", dict(z_arm=75.0)),
             ("arm impedance 66 ohm (track 15 % wide)", dict(z_arm=66.0)), ("resistor 0.5 nH series (0402 + pads)", dict(l_ind=0.5)),
             ("arm 3 is 2 % longer than arm 2", dict(imbalance=0.02))]
    for name, kw in cases:
        ts = kw.pop("theta_scale", 1.0)
        worst = [-99, 99, -99, -99]
        for f in np.linspace(*BAND, 7):
            S = s3(f, ts, ef, **kw)
            worst[0] = max(worst[0], db(S[0, 0])); worst[1] = min(worst[1], db(S[1, 0]))
            worst[2] = max(worst[2], db(S[1, 1])); worst[3] = max(worst[3], db(S[1, 2]))
        print(f"{name:44s} {worst[0]:7.1f} {worst[1]:7.2f} {worst[2]:7.1f} {worst[3]:8.1f}")
