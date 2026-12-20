import json

import numpy as np

from conftest import make_cfg
from radarsim.vectors import read_hex, write_vectors


def test_hex_roundtrip_negative_values(tmp_path):
    cfg = make_cfg(4)
    arr = np.array([[-2048, -1, 0], [1, 2047, -1000]])
    out = write_vectors(tmp_path, "adc", {"codes": arr}, {"codes": 12}, cfg)
    text = (out / "adc_codes.hex").read_text().split()
    assert text == ["800", "fff", "000", "001", "7ff", "c18"]   # ceil(12/4) = 3 hex digits, two's complement
    assert np.array_equal(read_hex(out / "adc_codes.hex", 12, (2, 3)), arr)
    assert np.array_equal(np.load(out / "adc.npz")["codes"], arr)


def test_manifest_contains_fingerprint(tmp_path):
    cfg = make_cfg(4)
    out = write_vectors(tmp_path, "fft", {"re": np.zeros((2, 4), dtype=np.int64)}, {"re": 18}, cfg, exponents={"re": 5})
    m = json.loads((out / "manifest.json").read_text())
    assert m["fingerprint"] == cfg.fingerprint()
    assert m["arrays"]["re"] == {"shape": [2, 4], "bits": 18, "file": "fft_re.hex"}
    assert m["exponents"] == {"re": 5}
    assert m["bfp_threshold"] == 54290
    assert m["config"]["adc"]["bits"] == 12
