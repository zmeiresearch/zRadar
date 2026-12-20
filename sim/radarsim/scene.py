"""Scene description: point targets, Tx->Rx leakage, static clutter, face geometry and the Rx element pattern."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


class ScenarioError(ValueError):
    """An invalid target or scene field."""


@dataclass(frozen=True)
class Target:
    """A point target in the global frame (x right, y boresight, z up).

    Range evolves as R(t) = R0 + v t over the frame; azimuth and elevation are held fixed (ASSUMPTION).
    ``phase_rad=None`` draws a random phase from the simulation rng.
    """
    range_m: float
    az_deg: float
    el_deg: float = 0.0
    velocity_mps: float = 0.0
    rcs_m2: float = 0.01
    rcs_model: str = "constant"
    phase_rad: float | None = None

    def __post_init__(self):
        for name in ("range_m", "az_deg", "el_deg", "velocity_mps", "rcs_m2"):
            if not math.isfinite(getattr(self, name)):
                raise ScenarioError(f"target.{name} ({getattr(self, name)}) must be finite")
        if not self.range_m > 0:
            raise ScenarioError(f"target.range_m ({self.range_m}) must be > 0")
        if not -90.0 <= self.el_deg <= 90.0:
            raise ScenarioError(f"target.el_deg ({self.el_deg}) must be in [-90, 90]")
        if self.rcs_m2 < 0:
            raise ScenarioError(f"target.rcs_m2 ({self.rcs_m2}) must be >= 0")
        if self.rcs_model not in ("constant", "swerling1"):
            raise ScenarioError(f"target.rcs_model ({self.rcs_model!r}) must be 'constant' or 'swerling1'")


@dataclass(frozen=True)
class Leakage:
    """Tx->Rx leakage: a static beat at the very low frequency 2 S tau (0.6-2 kHz for tau ~ 1 ns).

    ``isolation_db`` / ``delay_s`` / ``phase_deg`` are scalars or arrays of shape (n_tx, n_rx).
    """
    isolation_db: object = 50.0
    delay_s: object = 1e-9
    phase_deg: object = 0.0
    enabled: bool = True


@dataclass(frozen=True)
class Scene:
    targets: tuple = ()
    leakage: Leakage | None = None
    noise: bool = True
    seed: int | None = None

    def __post_init__(self):
        object.__setattr__(self, "targets", tuple(self.targets))


@dataclass(frozen=True)
class ResolvedTarget:
    """A target seen from the simulated face, with its per-frame random draws applied."""
    target: Target
    az_rel_deg: float
    el_deg: float
    u: np.ndarray = field(compare=False)
    rcs_m2: float
    phase_rad: float


def wall_clutter(range_m, az_center_deg, az_width_deg, el_deg, total_rcs_m2, n_points, seed):
    """Static scatterers (v = 0) spread over an azimuth sector; equal RCS summing to ``total_rcs_m2``, random phases."""
    rng = np.random.default_rng(seed)
    az = az_center_deg + (rng.random(n_points) - 0.5) * az_width_deg
    ph = rng.uniform(0.0, 2 * math.pi, n_points)
    return tuple(
        Target(range_m=range_m, az_deg=float(a), el_deg=el_deg, velocity_mps=0.0,
               rcs_m2=total_rcs_m2 / n_points, phase_rad=float(p))
        for a, p in zip(az, ph))


def _wrap_deg(a):
    return (a + 180.0) % 360.0 - 180.0


def face_direction(target, cfg):
    """(az_rel_deg, el_deg, u) in the face frame, or None when the target is behind the face (|az_rel| >= 90)."""
    az_rel = _wrap_deg(target.az_deg - cfg.array.face_boresight_deg)
    if abs(az_rel) >= 90.0:
        return None
    a, e = math.radians(az_rel), math.radians(target.el_deg)
    u = np.array([math.cos(e) * math.sin(a), math.cos(e) * math.cos(a), math.sin(e)])
    return az_rel, target.el_deg, u


def element_gain_lin(az_rel_deg, cfg):
    """Rx element power pattern cos^q(az_rel), q chosen so 45 deg gives -scan_loss_45_db; flat in elevation (D8)."""
    az = np.asarray(az_rel_deg, dtype=float)
    q = cfg.array.scan_loss_45_db / (-10 * math.log10(math.cos(math.radians(45.0))))
    return np.where(np.abs(az) < 90.0, np.cos(np.radians(np.clip(az, -90.0, 90.0))) ** q, 0.0)[()]


def draw_rcs(target, rng):
    """Swerling 1: sigma * Exp(1), drawn once per frame; the constant model consumes no randomness."""
    if target.rcs_model == "swerling1":
        return target.rcs_m2 * float(rng.exponential())
    return target.rcs_m2


def rx_positions(cfg):
    """(n_rx, 3) element positions in the face frame, metres."""
    n = cfg.array.n_rx
    p = np.zeros((n, 3))
    p[:, 0] = (np.arange(n) - (n - 1) / 2) * cfg.rx_spacing
    return p


def tx_positions(cfg):
    """(n_tx, 3) Tx positions in the face frame: stacked vertically, Tx i at z = i d_tx."""
    p = np.zeros((cfg.array.n_tx, 3))
    p[:, 2] = np.arange(cfg.array.n_tx) * cfg.tx_spacing
    return p


def resolve_targets(scene, cfg, rng):
    """Drop targets behind the face, draw RCS (Swerling) and phase per target, in target order."""
    out = []
    for t in scene.targets:
        d = face_direction(t, cfg)
        if d is None:
            continue
        az_rel, el, u = d
        rcs = draw_rcs(t, rng)
        phase = t.phase_rad if t.phase_rad is not None else float(rng.uniform(0.0, 2 * math.pi))
        out.append(ResolvedTarget(t, az_rel, el, u, rcs, phase))
    return out


def leakage_arrays(leak, cfg):
    """(isolation_db, delay_s, phase_rad), each broadcast to (n_tx, n_rx)."""
    shape = (cfg.array.n_tx, cfg.array.n_rx)
    iso = np.broadcast_to(np.asarray(leak.isolation_db, dtype=float), shape).copy()
    delay = np.broadcast_to(np.asarray(leak.delay_s, dtype=float), shape).copy()
    phase = np.radians(np.broadcast_to(np.asarray(leak.phase_deg, dtype=float), shape)).copy()
    return iso, delay, phase
