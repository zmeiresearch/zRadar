"""2D quasi-static cross-section solver for microstrip on the JLC04161H-7628 top layer (2026-11-07).
Finite differences on a uniform grid: Laplace's equation div(eps grad V) = 0 with the strip at 1 V and the L2 ground (and a distant
grounded box) at 0 V. C per metre from the field energy, once with the real dielectrics and once all air:
Z0 = 1 / (c * sqrt(C * C_air)), eeff = C / C_air. Includes the copper thickness and the solder mask (0.03 mm over the laminate,
0.015 mm over the copper, er 3.8: JLC's figures). Static values; dispersion at 5.8 GHz adds about 1 % to eeff for these lines.
Run with the openEMS venv (needs scipy): ~/opt/openEMS/venv/bin/python design/openems/xsection.py"""
import math, sys
import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

EPS0, C0 = 8.8541878128e-12, 299792458.0
H, ER, TCU = 0.2104, 4.4, 0.035
MASK_SUB, MASK_CU, ER_MASK = 0.030, 0.015, 3.8

def solve(w, t=TCU, mask=True, dx=0.005, half_width=2.0, top=1.5, er=ER, h=H):
    # x spacing puts the strip edges on nodes, z spacing puts the laminate surface on a node
    hx = (w / 2) / max(1, round((w / 2) / dx)); hz = h / max(1, round(h / dx))
    nxh = int(round(half_width / hx)); nx = 2 * nxh + 1; nz = int(round(top / hz)) + 1
    x = (np.arange(nx) - nxh) * hx; z = np.arange(nz) * hz
    half_width, top = x[-1], z[-1]
    X, Z = np.meshgrid(x, z, indexing="ij")
    # permittivity per cell (cell centres): cell (i, j) spans x[i]..x[i+1], z[j]..z[j+1]
    xc = (x[:-1] + x[1:]) / 2; zc = (z[:-1] + z[1:]) / 2
    XC, ZC = np.meshgrid(xc, zc, indexing="ij")
    eps = np.ones_like(XC)
    eps[ZC < h] = er
    strip_cells = (abs(XC) < w / 2) & (ZC > h) & (ZC < h + t)
    if mask:
        eps[(ZC > h) & (ZC < h + MASK_SUB) & ~strip_cells] = ER_MASK
        eps[(abs(XC) < w / 2 + MASK_CU) & (ZC > h + t) & (ZC < h + t + MASK_CU)] = ER_MASK
        eps[(abs(XC) > w / 2) & (abs(XC) < w / 2 + MASK_CU) & (ZC > h) & (ZC < h + t + MASK_CU)] = ER_MASK
    # node classes
    strip = (abs(X) <= w / 2 + 1e-9) & (Z >= h - 1e-9) & (Z <= h + max(t, 0) + 1e-9)
    ground = (Z <= 1e-9) | (abs(X) >= half_width - 1e-9) | (Z >= top - 1e-9)
    fixed = strip | ground
    idx = -np.ones((nx, nz), int); free = ~fixed; idx[free] = np.arange(free.sum())
    # coupling coefficients between neighbouring nodes: average eps of the two cells sharing each edge
    def e_cell(i, j):
        i = np.clip(i, 0, nx - 2); j = np.clip(j, 0, nz - 2); return eps[i, j]
    I, J = np.nonzero(free)
    rows, cols, vals = [], [], []
    rhs = np.zeros(free.sum()); diag = np.zeros(free.sum())
    k = idx[I, J]
    for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1)):
        if di != 0:   # x-edge between (i, j) and (i+di, j): cells (min(i, i+di), j-1) and (min(i, i+di), j); weight hz/hx
            ii = np.minimum(I, I + di); c = (e_cell(ii, J - 1) + e_cell(ii, J)) / 2 * hz / hx
        else:
            jj = np.minimum(J, J + dj); c = (e_cell(I - 1, jj) + e_cell(I, jj)) / 2 * hx / hz
        In, Jn = I + di, J + dj
        diag += c
        nb_free = free[In, Jn]
        rows.append(k[nb_free]); cols.append(idx[In[nb_free], Jn[nb_free]]); vals.append(-c[nb_free])
        nb_strip = strip[In, Jn] & ~nb_free
        np.add.at(rhs, k[nb_strip], c[nb_strip] * 1.0)
    A = sp.csr_matrix((np.r_[diag, np.concatenate(vals)], (np.r_[k, np.concatenate(rows)], np.r_[k, np.concatenate(cols)])), shape=(free.sum(),) * 2)
    V = np.zeros((nx, nz)); V[strip] = 1.0
    V[free] = spla.spsolve(A.tocsc(), rhs)
    # energy per metre: W = 1/2 sum eps0 eps |grad V|^2 * cell area; C = 2 W / V^2 (cell-centred gradients)
    dVx = (V[1:, :-1] - V[:-1, :-1] + V[1:, 1:] - V[:-1, 1:]) / (2 * hx)
    dVz = (V[:-1, 1:] - V[:-1, :-1] + V[1:, 1:] - V[1:, :-1]) / (2 * hz)
    def cap(epsm): return EPS0 * np.sum(epsm * (dVx ** 2 + dVz ** 2)) * hx * hz      # V/mm squared times mm^2: F/m
    return cap, eps, (dVx, dVz)

def line(w, **kw):
    cap, eps, _ = solve(w, **kw)
    C = cap(eps)
    cap0, eps0, _ = solve(w, mask=False, er=1.0, **{k: v for k, v in kw.items() if k not in ("mask", "er")})
    Ca = cap0(np.ones_like(eps0))
    return 1 / (C0 * math.sqrt(C * Ca)), C / Ca

if __name__ == "__main__":
    dx = float(sys.argv[1]) if len(sys.argv) > 1 else 0.005
    print(f"grid {dx * 1000:.1f} um; JLC: 70.7 ohm at 0.164 mm, 50 ohm at 0.3586 mm (35 um copper, mask)")
    for w in (0.164, 0.3586):
        for t, m in ((0.0, False), (0.0, True), (TCU, False), (TCU, True)):
            z, e = line(w, t=t, mask=m, dx=dx)
            print(f"  w {w:.4f} mm, copper {t * 1000:4.0f} um, mask {'yes' if m else 'no ':3s}: Z0 {z:6.2f} ohm, eeff (static) {e:.3f}")
