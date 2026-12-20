"""5.8 GHz FMCW DBF radar - per-channel receiver link budget."""
import math
db = lambda x: 10*math.log10(x)
lin = lambda d: 10**(d/10)
c, k, T0 = 3e8, 1.380649e-23, 290
kT_dbm = db(k*T0*1000)                        # -174 dBm/Hz

# ---------------- system parameters ----------------
f0, B          = 5.8e9, 100e6                 # 100 MHz chirp: guard bands for flyback/reference tolerance, narrow-band VCO options
lam            = c/f0
T_chirp        = 200e-6                       # chirp repetition interval
T_active       = 160e-6                       # active up-ramp (sets the slope)
T_win          = 446/(25e6/8)                 # effective record: 446 decimated outputs, 142.7 us (ADC from 12 us, D16 `inside`, PROCESSING.md §2)
n_chirps       = 256                          # 2 Tx TDM x 128
fs             = 25e6/8                       # effective (decimated) sample rate: AFE 25 MS/s ÷ 8
n_rx           = 8                            # Rx channels per face
EIRP_dbm       = 14.0                         # ETSI 25 mW
G_tx_dbi       = 5.0                          # flood Tx
G_col_dbi      = 11.0                         # one Rx column: 8 patches, csc2 -2 dB, feed -1 dB
sigma_t        = 0.01                         # target RCS m^2
S              = B/T_active                   # chirp slope (Hz/s) over the active ramp
fb             = lambda R: 2*R*S/c            # beat frequency
Ae_col         = lin(G_col_dbi)*lam**2/(4*math.pi)

# ---------------- RF/IF cascade (name, gain dB, NF dB) ----------------
# Real RF card in sensitive mode (LNA2 in path, no BFCN), from design/rf_cascade.py: keep in step (owner, 2026-12-04;
# was a generic chain with SSB NF 1.42 dB). The IF preamp is the OPA1611 (~1.3 nV/rtHz vs 0.91 nV/rtHz of 50 ohm ->
# NF ~4.8 dB); AFE/ADC noise is in the levels section below (< 0.1 dB).
chain = [("Antenna feed/connector", -0.3, 0.3),
         ("LNA PMA3-83LN+",         20.7, 1.56),
         ("Switch JSW2-63DR+",      -0.57, 0.57),
         ("LNA2 PMA3-83LN+",        20.7, 1.56),
         ("Switch JSW2-63DR+",      -0.57, 0.57),
         ("Mixer MCA1-80LH+",       -7.1, 7.1),
         ("IF preamp OPA1611 x10",  20.0, 4.8)]
def cascade(chain):
    F, G = 1.0, 1.0
    rows = []
    for name, g, nf in chain:
        F += (lin(nf)-1)/G
        G *= lin(g)
        rows.append((name, g, nf, db(G), db(F)))
    return rows
rows = cascade(chain)
NF_ssb = rows[-1][4]
G_total = rows[-1][3]
DSB_penalty = 3.0                              # real (non-IQ) mixer: image-band noise folds in
NF_eff = NF_ssb + DSB_penalty

print("=== Receiver cascade ===")
print(f"{'stage':26s}{'G':>6s}{'NF':>6s}{'cumG':>8s}{'cumNF':>8s}")
for r in rows: print(f"{r[0]:26s}{r[1]:6.1f}{r[2]:6.1f}{r[3]:8.1f}{r[4]:8.2f}")
print(f"SSB NF {NF_ssb:.2f} dB, + real-mixer DSB penalty {DSB_penalty} dB -> effective {NF_eff:.2f} dB")
print(f"Total RF->IF preamp output gain {G_total:.1f} dB")

# ---------------- target SNR ----------------
def Pr_dbm(R, sigma, G_rx_dbi=G_col_dbi, eirp=EIRP_dbm):
    Ae = lin(G_rx_dbi)*lam**2/(4*math.pi)
    return eirp + db(sigma*Ae/((4*math.pi)**2*R**4))

# Detector: CA-CFAR on the non-coherent sum of the 16 virtual channels, measured against the ideal coherent threshold
# (sim/examples/06_detection_loss.py, 2026-12-05: 3.63 dB at Pd 0.5 + 0.12 dB for a true Pfa 1e-6; 3.1 dB of it is the
# non-coherent sum). It includes range/Doppler straddle; there is no angle taper or angle straddle before detection
# (DBF runs on detected cells only). Booked this way by the owner, 2026-12-05 (was angle taper 0.5 + straddle 1.0).
losses = {"range window (Hann)": 1.8, "Doppler window": 1.8,
          "detector (16-ch sum + CFAR + straddle)": 3.75, "radome/misc": 0.5}
L_db = sum(losses.values())
T_coh = n_chirps*T_win
G_proc = db(T_coh) + db(n_rx)                  # coherent: time-bandwidth x channels
print(f"\n=== Processing ===\nbeat slope {fb(1)/1e3:.2f} kHz/m, fb(300 m) = {fb(300)/1e6:.2f} MHz, "
      f"Nyquist range {fs/2/fb(1):.0f} m")
print(f"samples/chirp {T_active*fs:.0f}, range-bin width {1/T_active/1e3:.2f} kHz, "
      f"frame {n_chirps*T_chirp*1e3:.1f} ms, coherent time {T_coh*1e3:.1f} ms")
print(f"v_unamb (per Tx, TDM x2) = +/-{lam/(4*2*T_chirp):.1f} m/s, v_res = {lam/(2*n_chirps*T_chirp):.2f} m/s")
print("losses:", ", ".join(f"{k} {v}" for k, v in losses.items()), f"= {L_db:.1f} dB")

def snr(R, sigma=sigma_t, scan_db=0, nf=NF_eff):
    return Pr_dbm(R, sigma) + scan_db - (kT_dbm + nf) + G_proc - L_db
print(f"\n=== Target sigma={sigma_t} m^2 ===")
print(f"{'R(m)':>6s}{'Pr/ch(dBm)':>12s}{'SNR/ch/chirp':>14s}{'SNR final':>11s}")
for R in (50, 100, 150, 200, 250, 300):
    s1 = Pr_dbm(R, sigma_t) - (kT_dbm + NF_eff + db(1/T_active))
    print(f"{R:6d}{Pr_dbm(R,sigma_t):12.1f}{s1:14.1f}{snr(R):11.1f}")
def rmax(th, scan_db=0, nf=NF_eff):
    lo, hi = 1, 5000
    for _ in range(60):
        m = (lo+hi)/2
        lo, hi = (m, hi) if snr(m, scan_db=scan_db, nf=nf) > th else (lo, m)
    return lo
for th, lbl in ((12.8, "12.8 dB (Sw-1, Pd 0.5)"), (21.2, "21.2 dB (Sw-1, Pd 0.9)")):
    print(f"Rmax @ {lbl:28s}: boresight {rmax(th):4.0f} m, 45deg {rmax(th,-2.5):4.0f} m "
          f"| with IQ receiver: {rmax(th,nf=NF_ssb):4.0f} / {rmax(th,-2.5,nf=NF_ssb):4.0f} m")

# ---------------- levels / dynamic range ----------------
# Real IF chain and gain plan (design/RF_DESIGN_INPUT.md §3-4.5, design/CARRIER_DESIGN_INPUT.md §5 "Gain plan"):
# RF card (two modes, numbers from design/rf_cascade.py: keep in step) -> OPA1611 G = 10 -> ground-sensed pair ->
# carrier coupling caps -> AFE5801 VGA (+8 dB sensitive, +26 dB robust) -> 12-bit ADC, 2 Vpp full scale.
# High-pass: RF card C201 4.7 nF C0G ~29 kHz (RF rev 0.3.9; 47 nF / 3 kHz before) + carrier 3.3 nF into the AFE's 5 kOhm 9.6 kHz (both 1st order); RC LPF ~5 MHz.
# Worked in volts: the AFE input is high impedance, so dBm only up to the mixer IF port (50 ohm).
P_tx = EIRP_dbm - G_tx_dbi
iso = 50.0
MODES = {  # name: (RF gain antenna -> mixer IF incl. conversion loss, gain antenna -> mixer RF input, SSB NF, AFE gain)
    "sensitive": (32.9, 40.0, 1.88, 8.0),
    "robust":    (11.9, 19.0, 2.02, 26.0)}
G_pre_v = 10.0                                 # OPA1611 voltage gain
e_pre = 1.3e-9                                 # OPA1611 + gain network, V/rtHz at its input (rf_cascade.py)
HPF_FC, LPF_FC = (29.4e3, 9.6e3), 5e6
ADC_FS_v = 2/(2*math.sqrt(2))                  # 2 Vpp differential = 0.707 V rms
ADC_SNR_db, fs_adc = 66.0, 25e6                # AFE5801: 12-bit, 66 dBc, 25 MS/s then decimated ÷8
e_adc = ADC_FS_v/10**(ADC_SNR_db/20)/math.sqrt(fs_adc/2)   # ADC noise density, V/rtHz at the ADC
B_noise = 5e6                                  # thermal noise bandwidth before the ADC (RC LPF + AAF)
def filt_db(f):
    a = sum(-10*math.log10(1+(fc/f)**2) for fc in HPF_FC)
    return a - 10*math.log10(1+(f/LPF_FC)**2)
v50 = lambda dbm: math.sqrt(lin(dbm)/1000*50)  # dBm into 50 ohm -> V rms
dbfs = lambda v: 20*math.log10(v/ADC_FS_v)

print(f"\n=== Levels (Tx conducted {P_tx:.0f} dBm, Tx/Rx isolation {iso:.0f} dB, leakage {P_tx-iso:.0f} dBm at the LNA) ===")
print(f"ADC: FS {ADC_FS_v:.3f} V rms, noise density {e_adc*1e9:.0f} nV/rtHz; real mixer adds {DSB_penalty} dB of image-band noise")
print(f"{'mode':10s}{'AFE dB':>7s}{'noise@conn':>12s}{'thermal/ADC':>13s}{'noise penalty':>14s}{'thermal rms':>12s}"
      f"{'leak 0.6k':>10s}{'leak 2k':>9s}")
for m, (g_if, g_rf, nf, g_afe) in MODES.items():
    e_if = math.sqrt(lin(kT_dbm + nf + DSB_penalty + g_if)/1000*50)   # V/rtHz at the mixer IF
    e_conn = G_pre_v*math.sqrt(e_if**2 + e_pre**2)                    # at the RMI connector (IF_P - IF_N)
    g = 10**(g_afe/20)
    ratio = 20*math.log10(e_conn*g/e_adc)
    pen = 10*math.log10(1 + 10**(-ratio/10))
    th_rms = dbfs(e_conn*g*math.sqrt(B_noise))
    leak = [dbfs(v50(P_tx - iso + g_rf - 7.1)*G_pre_v*g*10**(filt_db(f)/20)) for f in (600, 2000)]
    print(f"{m:10s}{g_afe:7.0f}{e_conn*1e9:9.0f} nV{ratio:10.1f} dB{pen:11.2f} dB{th_rms:8.1f} dBFS"
          f"{leak[0]:10.1f}{leak[1]:9.1f}")
print("(thermal/ADC: in-band density ratio; thermal rms over ~5 MHz sets the noise-to-clipping margin; "
      "leak = Tx-leakage beat at 0.6 / 2 kHz in dBFS, a sinusoid approximation)")
print(f"\n{'reflector':28s}{'R':>5s}{'fb kHz':>8s}{'Pr dBm':>8s}{'filt dB':>8s}{'sens dBFS':>10s}{'rob dBFS':>10s}")
refl = [("drone 0.01 m2", 10, 0.01), ("drone 0.01 m2", 50, 0.01), ("drone 0.01 m2", 200, 0.01),
        ("car 10 m2", 20, 10), ("wall/building 1000 m2", 30, 1000),
        ("building 1000 m2", 100, 1000), ("building 10000 m2", 200, 1e4)]
for n, R, s in refl:
    p = Pr_dbm(R, s); a = filt_db(fb(R))
    lv = [dbfs(v50(p + g_if)*G_pre_v*10**(g_afe/20)*10**(a/20)) for g_if, _, _, g_afe in MODES.values()]
    print(f"{n:28s}{R:5d}{fb(R)/1e3:8.0f}{p:8.1f}{a:8.1f}{lv[0]:10.1f}{lv[1]:10.1f}")

# ---------------- phase-noise from strong reflectors ----------------
L_pn = -105.0                                  # dBc/Hz, PLL in-band (ADF4159-class @5.8 GHz)
print(f"\n=== Phase-noise floor (L = {L_pn} dBc/Hz) vs thermal {kT_dbm+NF_eff:.1f} dBm/Hz, "
      f"seen by a target at 200 m (fb {fb(200)/1e3:.0f} kHz) ===")
for n, P, R in (("Tx leakage (tau~1 ns)", P_tx-iso, 0.15),
                ("car 10 m2 @20 m", Pr_dbm(20, 10), 20),
                ("wall 1000 m2 @30 m", Pr_dbm(30, 1000), 30),
                ("building 1e4 m2 @100 m", Pr_dbm(100, 1e4), 100)):
    tau = 2*R/c; off = abs(fb(200)-fb(R))
    corr = db(4*math.sin(math.pi*off*tau)**2)
    pn = P + L_pn + corr
    print(f"{n:26s} P={P:6.1f} dBm  offset {off/1e3:5.0f} kHz  decorr {corr:6.1f} dB  "
          f"-> {pn:7.1f} dBm/Hz  ({pn-(kT_dbm+NF_eff):+5.1f} dB vs thermal)")
