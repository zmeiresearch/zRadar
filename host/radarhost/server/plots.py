"""Binary plot messages for the bench page (design/UI_PLAN.md U3).

Frame layout: uint32 LE header length, JSON header (padded so the arrays start 8-byte aligned), then the arrays. The header
lists them in "parts": name, dtype ("u1", "i2", "f4"), shape, offset (from the start of the message), so the page wraps
each one in a typed-array view without copying. Kinds:
- "rd": range-Doppler power of the newest processed frame as uint8 over [db_lo, db_hi] (rd), plus the range profile
  (peak over Doppler, dB, float32) and the detection cells; axes from the processing.
- "raw": a raw capture, int16 (8, 4096) at 25 MS/s (sign-extended 12-bit codes), and Hann-window spectra in dBFS
  (0 dBFS = full-scale sine, 2048 codes peak), float32 (8, 2049).
"""
import json
import struct

import numpy as np

FS_RAW = 25e6
FULL_SCALE = 2048.0


def pack(header, parts):
    """parts: list of (name, ndarray). Returns bytes."""
    arrays = [(n, np.ascontiguousarray(a)) for n, a in parts]
    desc = [{"name": n, "dtype": a.dtype.str.lstrip("<|"), "shape": list(a.shape), "nbytes": a.nbytes} for n, a in arrays]
    hdr = dict(header, parts=desc)
    # the JSON length depends on the offsets: two passes with generous fixed-width offsets
    for d in desc:
        d["offset"] = 10 ** 9
    raw = json.dumps(hdr, separators=(",", ":")).encode()
    start = (4 + len(raw) + 7) // 8 * 8
    off = start
    for d in desc:
        d["offset"] = off
        off += (d["nbytes"] + 7) // 8 * 8
    raw = json.dumps(hdr, separators=(",", ":")).encode()
    raw += b" " * (start - 4 - len(raw))                      # same length or shorter than the first pass
    out = bytearray(struct.pack("<I", len(raw)) + raw)
    for (_, a), d in zip(arrays, desc):
        out += a.tobytes() + b"\0" * ((-d["nbytes"]) % 8)
    return bytes(out)


def unpack(msg):
    """Inverse of pack (tests and Python clients)."""
    n = struct.unpack_from("<I", msg)[0]
    hdr = json.loads(msg[4:4 + n])
    arrays = {d["name"]: np.frombuffer(msg, dtype=np.dtype(d["dtype"]), count=int(np.prod(d["shape"])),
                                       offset=d["offset"]).reshape(d["shape"]) for d in hdr["parts"]}
    return hdr, arrays


def rd_message(products, frame_no, detections, source):
    p = products.rd_power
    db = 10.0 * np.log10(np.maximum(p, 1e-30))
    finite = db[np.isfinite(db)]
    lo = float(np.percentile(finite, 50)) - 3.0                    # a little below the median (noise floor)
    hi = max(float(finite.max()), lo + 10.0)
    img = np.clip((db - lo) / (hi - lo) * 255.0, 0, 255).astype(np.uint8)
    prof = db.max(axis=0).astype(np.float32)
    r, v = products.range_axis_m, products.velocity_axis_mps
    hdr = {"kind": "rd", "frame": int(frame_no), "source": source, "db_lo": round(lo, 2), "db_hi": round(hi, 2),
           "range_m": [float(r[0]), float(r[-1])], "velocity_mps": [float(v[0]), float(v[-1])],
           "dets": [[d["doppler_bin"], d["range_bin"], d["range_m"], d["velocity_mps"], d["snr_db"]] for d in detections]}
    return pack(hdr, [("rd", img), ("profile", prof)])


def spectra(samples):
    """samples int16 (n_ch, n) -> dBFS (n_ch, n/2 + 1) with a Hann window (coherent gain corrected), DC removed."""
    x = samples.astype(np.float64)
    x -= x.mean(axis=1, keepdims=True)
    w = np.hanning(x.shape[1])
    amp = np.abs(np.fft.rfft(x * w, axis=1)) * 2.0 / w.sum()
    amp[:, 0] /= 2.0                                               # DC and (even n) Nyquist have no mirror image
    if x.shape[1] % 2 == 0:
        amp[:, -1] /= 2.0
    return (20.0 * np.log10(np.maximum(amp, 1e-6) / FULL_SCALE)).astype(np.float32)


def raw_message(samples, info):
    spec = spectra(samples)
    hdr = {"kind": "raw", "fs_hz": FS_RAW, "full_scale": FULL_SCALE, "summary": raw_summary(samples), **info}
    return pack(hdr, [("samples", samples.astype(np.int16)), ("spectrum", spec)])


def raw_summary(samples):
    """Per channel: DC, AC rms (codes), strongest non-DC spectral line (Hz, dBFS)."""
    spec = spectra(samples)
    f = np.fft.rfftfreq(samples.shape[1], 1 / FS_RAW)
    out = []
    for ch in range(samples.shape[0]):
        x = samples[ch].astype(float)
        k = int(np.argmax(spec[ch, 3:])) + 3
        flat = float(x.std()) == 0.0                                  # powered-down channel: constant output
        out.append({"ch": ch + 1, "dc": round(float(x.mean()), 1), "rms": round(float(x.std()), 2),
                    "peak_hz": None if flat else round(float(f[k])), "peak_dbfs": None if flat else round(float(spec[ch, k]), 1)})
    return out
