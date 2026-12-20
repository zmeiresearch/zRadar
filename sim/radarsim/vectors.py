"""Integer test-vector export: ``name.npz``, one ``.hex`` per array and ``manifest.json``.

Hex format: two's complement, ceil(bits/4) hex digits per line, row-major (C order); the shape is in the manifest.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import fixedpoint


def _to_hex_lines(arr, bits):
    digits = (bits + 3) // 4
    mask = (1 << bits) - 1
    flat = np.asarray(arr, dtype=np.int64).reshape(-1)
    return [format(int(v) & mask, f"0{digits}x") for v in flat]


def write_vectors(out_dir, name, arrays, widths, cfg, exponents=None):
    """Write the vectors of one stage; returns the output directory."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    arrays = {k: np.asarray(v) for k, v in arrays.items()}
    missing = set(arrays) - set(widths)
    if missing:
        raise ValueError(f"write_vectors: no width given for {sorted(missing)}")
    np.savez(out_dir / f"{name}.npz", **arrays)
    for key, arr in arrays.items():
        (out_dir / f"{name}_{key}.hex").write_text("\n".join(_to_hex_lines(arr, widths[key])) + "\n")
    manifest = {
        "name": name,
        "arrays": {k: {"shape": list(a.shape), "bits": int(widths[k]), "file": f"{name}_{k}.hex"}
                   for k, a in arrays.items()},
        "exponents": {k: int(v) for k, v in (exponents or {}).items()},
        "bfp_threshold": fixedpoint.bfp_threshold(cfg.fixed.fft_data_bits),
        "fingerprint": cfg.fingerprint(),
        "config": cfg.to_dict(),
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True, default=str))
    return out_dir


def read_hex(path, bits, shape):
    """Read a ``.hex`` vector back into a signed int64 array of ``shape``."""
    vals = [int(line, 16) for line in Path(path).read_text().split()]
    arr = np.array(vals, dtype=np.int64)
    arr = np.where(arr >= 1 << (bits - 1), arr - (1 << bits), arr)
    return arr.reshape(shape)
