#!/usr/bin/env python3
"""Passive 3rd-order loop filter for the LO PLL (LMX2491 + V940ME03-LF).

Independent cross-check for TI PLLatinum Sim (the owner's tool of record).
Topology (LMX2491 datasheet Fig. 14 / our pll sheet):
    CPout --+-- R3 --+-- Vtune (VCO)
            |        |
            C1       C3 (|| VCO tune-port capacitance)
            |        |
            R2      GND
            |
            C2
            |
           GND
Design method: Banerjee, "PLL Performance, Simulation and Design" (5th ed.),
3rd-order passive, gamma = 1, T3/T1 ratio chosen by the user. The results are
then re-checked with the exact impedance, the VCO tune capacitance and E-series
values, over the Kvco spread and the charge-pump settings.

Usage:  python3 -I design/lo_loopfilter.py
"""
import math
import cmath

# --- inputs (sources in design/LO_DESIGN_INPUT.md 3.2-3.4) -------------------
F_PD = 100e6            # phase-detector frequency, R = 1
F_OUT = 5.80e9          # centre of the 5.75-5.85 GHz chirp
N = F_OUT / F_PD        # 58
ICP = 2.5e-3            # design charge-pump current (LMX2491 CPG 1..31 x 100 uA)
KVCO = 85e6             # Hz/V, V940ME03-LF average (datasheet Rev A1)
C_VCO = 50e-12          # V940 tune-port capacitance, datasheet maximum
FC = 200e3              # target loop bandwidth (open-loop unity gain)
PM = 50.0               # target phase margin, degrees
T31 = 0.4               # T3/T1 pole ratio: higher = more spur/sigma-delta filtering, less PM

# Values chosen in PLLatinum Sim (owner, 2026-11-11; 49.1 deg / 212 kHz), simulated in the time domain
CHOSEN = dict(C1=390e-12, C2=5.6e-9, C3=33e-12, R2=390.0, R3=1500.0)
# Chirp (LO_DESIGN_INPUT 3.2): dwell, 100 MHz up in 160 us, down in 25 us, dwell 15 us
T_UP, T_DOWN, T_DWELL, BW_CHIRP = 160e-6, 25e-6, 15e-6, 100e6

E12 = [1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2]
E24 = [1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0,
       3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1]


def nearest(x, series):
    d = 10 ** math.floor(math.log10(x))
    cands = [s * d for s in series] + [10 * d]
    return min(cands, key=lambda c: abs(math.log(c / x)))


def design(icp, kvco, n, fc, pm_deg, t31):
    """Banerjee 3rd-order passive design, gamma = 1. Returns C1, C2, C3, R2, R3."""
    wc = 2 * math.pi * fc
    phi = math.radians(pm_deg)
    gamma = 1.0
    # Solve for T1: PM = atan(gamma/(wc*T1*(1+T31))) - atan(wc*T1) - atan(wc*T1*T31)
    lo, hi = 1e-12, 1e-3
    for _ in range(200):
        t1 = math.sqrt(lo * hi)
        p = (math.atan(gamma / (wc * t1 * (1 + t31))) - math.atan(wc * t1)
             - math.atan(wc * t1 * t31))
        if p > phi:
            lo = t1
        else:
            hi = t1
    t3 = t31 * t1
    t2 = gamma / (wc ** 2 * (t1 + t3))
    k = icp * kvco  # A*Hz/V; the 2*pi of Kphi and Kvco cancel
    a0 = (k / (n * wc ** 2)) * math.sqrt((1 + (wc * t2) ** 2)
                                        / ((1 + (wc * t1) ** 2) * (1 + (wc * t3) ** 2)))
    a1 = a0 * (t1 + t3)
    a2 = a0 * t1 * t3
    c1 = a2 / t2 ** 2 * (1 + math.sqrt(1 + t2 / a2 * (t2 * a0 - a1)))
    c3 = (-t2 ** 2 * c1 ** 2 + t2 * a1 * c1 - a2 * a0) / (t2 ** 2 * c1 - a2)
    c2 = a0 - c1 - c3
    r2 = t2 / c2
    r3 = a2 / (c1 * c3 * t2)
    return dict(C1=c1, C2=c2, C3=c3, R2=r2, R3=r3)


def zfilt(f, p, c_vco=0.0):
    """Transimpedance Vtune/Icp of the filter (V/A) at frequency f."""
    s = 2j * math.pi * f
    c3 = p['C3'] + c_vco
    z_shunt = 1 / (s * p['C1']) if p['C1'] else math.inf
    z_ser = p['R2'] + 1 / (s * p['C2'])
    z_a = 1 / (1 / z_shunt + 1 / z_ser)               # node at CPout
    z_out = p['R3'] + 1 / (s * c3)                    # R3 into C3
    z_in = 1 / (1 / z_a + 1 / z_out)
    return z_in * (1 / (s * c3)) / z_out              # divider to Vtune


def open_loop(f, p, icp, kvco, n, c_vco):
    s = 2j * math.pi * f
    return icp * zfilt(f, p, c_vco) * kvco / (s * n)   # Kphi*Kvco = Icp/2pi * 2pi*Kvco


def bw_pm(p, icp, kvco, n, c_vco):
    lo, hi = 1e3, 10e6
    for _ in range(100):
        f = math.sqrt(lo * hi)
        if abs(open_loop(f, p, icp, kvco, n, c_vco)) > 1:
            lo = f
        else:
            hi = f
    g = open_loop(f, p, icp, kvco, n, c_vco)
    pm = 180 + math.degrees(cmath.phase(g))
    return f, pm


def fmt(p):
    return (f"C1 {p['C1']*1e12:7.0f} pF   C2 {p['C2']*1e9:6.2f} nF   C3 {p['C3']*1e12:6.0f} pF   "
            f"R2 {p['R2']:6.0f} ohm   R3 {p['R3']:6.0f} ohm")


def main():
    print(f"N = {N:.1f}, fPD = {F_PD/1e6:.0f} MHz, Icp = {ICP*1e3:.1f} mA, Kvco = {KVCO/1e6:.0f} MHz/V, "
          f"target {FC/1e3:.0f} kHz / {PM:.0f} deg, T3/T1 = {T31}")
    ideal = design(ICP, KVCO, N, FC, PM, T31)
    print("ideal (C3 total, incl. tune port):\n  " + fmt(ideal))
    c3_part = ideal['C3'] - C_VCO
    if c3_part <= 0:
        print("  C3 smaller than the tune-port capacitance: lower T31 or raise R3")
        return
    std = dict(C1=nearest(ideal['C1'], E12), C2=nearest(ideal['C2'], E12),
               C3=nearest(c3_part, E12), R2=nearest(ideal['R2'], E24),
               R3=nearest(ideal['R3'], E24))
    print(f"E12 C / E24 R (C3 part = {c3_part*1e12:.0f} pF, the VCO adds up to {C_VCO*1e12:.0f} pF):\n  "
          + fmt(std))
    t3 = std['R3'] * (std['C3'] + C_VCO)
    print(f"  third pole 1/(2 pi R3 C3) = {1/(2*math.pi*t3)/1e3:.0f} kHz (with 50 pF tune port), "
          f"{1/(2*math.pi*std['R3']*std['C3'])/1e3:.0f} kHz (0 pF)")

    print("\nCheck with E-series values (BW kHz / PM deg):")
    print("  Kvco MHz/V  Cvco pF   Icp 2.0 mA     Icp 2.5 mA     Icp 3.1 mA")
    for kv in (70e6, 85e6, 100e6):
        for cv in (0.0, C_VCO):
            row = []
            for icp in (2.0e-3, 2.5e-3, 3.1e-3):
                f, pm = bw_pm(std, icp, kv, N, cv)
                row.append(f"{f/1e3:5.0f} / {pm:4.1f}")
            print(f"  {kv/1e6:9.0f}  {cv*1e12:7.0f}   " + "   ".join(row))

    # Attenuation of the third pole at the sigma-delta / spur region and at fPD
    for f in (1e6, 5e6, 100e6):
        g = abs(open_loop(f, std, ICP, KVCO, N, C_VCO))
        print(f"  |G| at {f/1e6:5.0f} MHz: {20*math.log10(g):6.1f} dB")

    # Ramp tracking: a type-2 loop follows a frequency ramp with a constant phase error.
    # Phase acceleration = 2*pi*ramp_rate (rad/s^2) at the VCO, /N at the PFD.
    ramp = 0.625e6 / 1e-6   # Hz/s, 0.625 MHz/us
    # steady-state phase error = (2*pi*ramp/N) / (Kphi*Kvco/N * 1/C_total) ... evaluate numerically:
    c_tot = std['C1'] + std['C2'] + std['C3'] + C_VCO
    k = ICP * KVCO / N / c_tot          # 1/s^2 acceleration constant (low-f)
    theta = (2 * math.pi * ramp / N) / k
    print(f"\nRamp 0.625 MHz/us: steady-state PFD phase error {math.degrees(theta):.2f} deg "
          f"({theta/(2*math.pi)/F_PD*1e12:.1f} ps), i.e. a constant offset, no frequency error")

    print(f"\nChirp in the time domain, chosen values {fmt(CHOSEN)}:")
    print(f"  {T_UP*1e6:.0f} us up, {T_DOWN*1e6:.0f} us down, {T_DWELL*1e6:.0f} us dwell, "
          f"{BW_CHIRP/1e6:.0f} MHz; range bin 1/T_up = {1/T_UP/1e3:.2f} kHz")
    for kv in (70e6, 85e6, 100e6):
        report_chirp(CHOSEN, f"Kvco {kv/1e6:3.0f}", kvco=kv)


def chirp_sim(p, icp=ICP, kvco=KVCO, c_vco=C_VCO, n=N, periods=3, dt=2e-9):
    """Linear continuous-time PLL model driven by the commanded chirp.

    States: PFD phase error (cycles), C1, C2, C3(+tune port) voltages.
    Returns per-sample (t, f_cmd, f_err) for the last period, deviations in Hz.
    The charge pump is linear (Icp * phase error); cycle slips and the
    sigma-delta modulator are not modelled.
    """
    t_per = T_UP + T_DOWN + T_DWELL
    up, down = BW_CHIRP / T_UP, BW_CHIRP / T_DOWN
    c1, c2, c3 = p['C1'], p['C2'], p['C3'] + c_vco
    r2, r3 = p['R2'], p['R3']

    def fcmd(t):
        t %= t_per
        if t < T_UP:
            return up * t
        if t < T_UP + T_DOWN:
            return BW_CHIRP - down * (t - T_UP)
        return 0.0

    def deriv(t, x):
        th, v1, v2, v3 = x
        i = icp * th
        i2, i3 = (v1 - v2) / r2, (v1 - v3) / r3
        return ((fcmd(t) - kvco * v3) / n, (i - i2 - i3) / c1, i2 / c2, i3 / c3)

    x = (0.0, 0.0, 0.0, 0.0)     # locked at the bottom of the chirp, start of seg 0
    steps = int(round(t_per / dt))
    out = []
    t = 0.0
    for per in range(periods):
        for k in range(steps):
            if per == periods - 1 and k % 5 == 0:
                out.append((t - per * t_per, fcmd(t), kvco * x[3] - fcmd(t), x[0]))
            k1 = deriv(t, x)
            k2 = deriv(t + dt / 2, tuple(a + dt / 2 * b for a, b in zip(x, k1)))
            k3 = deriv(t + dt / 2, tuple(a + dt / 2 * b for a, b in zip(x, k2)))
            k4 = deriv(t + dt, tuple(a + dt * b for a, b in zip(x, k3)))
            x = tuple(a + dt / 6 * (b1 + 2 * b2 + 2 * b3 + b4)
                      for a, b1, b2, b3, b4 in zip(x, k1, k2, k3, k4))
            t += dt
    return out


def report_chirp(p, label, **kw):
    out = chirp_sim(p, **kw)
    dts = out[1][0] - out[0][0]
    up = [(t, e) for t, _, e, _ in out if t < T_UP]

    def settle(tol):
        last = 0.0
        for t, e in up:
            if abs(e) > tol:
                last = t
        return last

    peak_down = max(abs(e) for t, _, e, _ in out if T_UP <= t < T_UP + T_DOWN)
    peak_th = max(abs(th) for *_, th in out)
    end_dwell = out[-1][2]
    at5 = min(up, key=lambda r: abs(r[0] - 5e-6))[1]
    print(f"  {label}: peak error in the down-ramp {peak_down/1e3:7.0f} kHz; at the end of the dwell "
          f"{end_dwell/1e3:6.1f} kHz; peak PFD phase error {peak_th*360:5.1f} deg; at 5 us into the up-ramp {at5/1e3:6.2f} kHz; "
          f"|err| < 6.25 kHz after {settle(6.25e3)*1e6:4.1f} us, < 1 kHz after {settle(1e3)*1e6:4.1f} us")
    # beat-frequency error for a target at delay tau: e(t) - e(t - tau) (Tx and LO share the VCO)
    for rng in (30, 150, 600):
        tau = 2 * rng / 3e8
        lag = int(round(tau / dts))
        for t0 in (5e-6, 10e-6):
            errs = [abs(up[k][1] - up[k - lag][1]) for k in range(len(up))
                    if up[k][0] >= t0 and k - lag >= 0]
            print(f"      target {rng:4d} m: max beat error from {t0*1e6:2.0f} us on: {max(errs):8.1f} Hz", end="")
        print()


if __name__ == "__main__":
    main()
